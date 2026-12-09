from dateutil.relativedelta import relativedelta
from odoo import api, fields, models, _

SECTIONS = ('asset', 'liability', 'equity', 'income', 'expense')


class DeltaConsolReport(models.Model):
    _name = 'delta.consol.report'
    _description = 'Standalone and group results for one month'
    _order = 'month desc, id desc'

    name = fields.Char(compute='_compute_name')
    company_id = fields.Many2one(
        'res.company', required=True, string="Consolidation company",
        domain=[('is_consolidation_company', '=', True)],
        default=lambda s: s.env['res.company'].search([('is_consolidation_company', '=', True)], limit=1))
    month = fields.Date(required=True, default=lambda s: fields.Date.today().replace(day=1))
    scope = fields.Selection([('month', 'The month'), ('ytd', 'Year to date')], default='ytd', required=True,
                             string="Profit and loss covers")
    line_ids = fields.One2many('delta.consol.line', 'report_id')
    net_profit = fields.Float(compute='_compute_checks', string="Group net profit (USD)", digits=(16, 2))
    bs_check = fields.Float(compute='_compute_checks', string="Balance sheet check (must be 0)", digits=(16, 2))
    ic_left = fields.Float(compute='_compute_checks', string="Intercompany left in group (must be 0)", digits=(16, 2))
    in_transit = fields.Float(compute='_compute_checks', string="Intercompany in transit (USD)", digits=(16, 2))

    @api.depends('company_id', 'month', 'scope')
    def _compute_name(self):
        for r in self:
            r.name = '%s %s (%s)' % (r.company_id.name or '', r.month and r.month.strftime('%Y-%m') or '', r.scope)

    @api.depends('line_ids.amount_usd')
    def _compute_checks(self):
        ic_codes = {a.with_company(a.company_ids[:1]).code
                    for a in self.env['account.account'].sudo().search([('intercompany', '!=', False)])}
        for r in self:
            def tot(sec):
                return sum(r.line_ids.filtered(lambda l: l.section == sec).mapped('amount_usd'))
            transit = r.company_id.ic_transit_account_id.with_company(r.company_id).code
            by = {}
            for l in r.line_ids:
                if l.account_code in ic_codes and l.account_code != transit:
                    by[l.account_code] = by.get(l.account_code, 0.0) + l.amount_usd
            r.net_profit = tot('income') + tot('expense')
            r.bs_check = tot('asset') - (tot('liability') + tot('equity') + tot('result') + tot('cta'))
            r.ic_left = sum(abs(v) for v in by.values())
            r.in_transit = sum(r.line_ids.filtered(lambda l: l.account_code == transit).mapped('amount_usd')) if transit else 0.0

    def action_compute(self):
        self.ensure_one()
        consol = self.company_id
        m0 = self.month.replace(day=1)
        mend = m0 + relativedelta(months=1, days=-1)
        ystart = m0.replace(month=1)
        pl_from = m0 if self.scope == 'month' else ystart
        self.env['delta.elimination'].generate_range(consol, m0)
        self.line_ids.unlink()
        Line = self.env['account.move.line'].sudo()
        vals = []
        for comp in consol.consolidation_member_ids:
            lines = Line.with_company(comp).search([('company_id', '=', comp.id), ('parent_state', '=', 'posted'), ('date', '<=', mend)])
            vals += self._entity_rows(consol, comp, lines, pl_from, ystart, mend, 'member')
        moves = self.env['delta.elimination'].search(
            [('company_id', '=', consol.id), ('month', '<=', m0)]).mapped('move_id')
        elines = Line.with_company(consol).search([('move_id', 'in', moves.ids), ('parent_state', '=', 'posted')])
        vals += self._entity_rows(consol, consol, elines, pl_from, ystart, mend, 'elimination')
        for v in vals:
            v['report_id'] = self.id
        self.env['delta.consol.line'].create(vals)
        return True

    @api.model
    def _entity_rows(self, consol, ent, lines, pl_from, ystart, mend, kind):
        """Translate one entity into group currency.
        P&L: each line at the rate of its own date. Assets/liabilities: closing rate. Equity: historical rate.
        The cumulative translation adjustment is the balancing figure."""
        usd = consol.currency_id

        def conv(amount, d):
            return amount if ent.currency_id == usd else ent.currency_id._convert(amount, usd, consol, d)
        acc, ytd_loc, ytd_usd = {}, 0.0, 0.0
        for l in lines:
            a = l.account_id
            g = a.internal_group
            if g not in SECTIONS:
                continue
            r = acc.setdefault(a.code, {'name': a.name, 'g': g, 'loc': 0.0, 'usd': 0.0})
            if g in ('income', 'expense'):
                if l.date < ystart:
                    continue
                ytd_loc += l.balance
                ytd_usd += conv(l.balance, l.date)
                if l.date >= pl_from:
                    r['loc'] += l.balance
                    r['usd'] += conv(l.balance, l.date)
            elif g == 'equity':
                r['loc'] += l.balance
                r['usd'] += conv(l.balance, l.date)
            else:
                r['loc'] += l.balance
        rows, S = [], ytd_usd
        base = {'entity_id': ent.id, 'kind': kind, 'currency_id': ent.currency_id.id}
        for code, r in sorted(acc.items()):
            if r['g'] in ('asset', 'liability'):
                r['usd'] = conv(r['loc'], mend)
            if r['g'] in ('asset', 'liability', 'equity'):
                S += r['usd']
            sgn = 1.0 if r['g'] == 'asset' else -1.0
            if abs(r['loc']) < 0.005 and abs(r['usd']) < 0.005:
                continue
            rows.append(dict(base, section=r['g'], account_code=code, account_name=r['name'],
                             amount_local=sgn * r['loc'], amount_usd=sgn * r['usd']))
        rows.append(dict(base, section='result', account_code='RESULT', account_name=_("Current-year result (YTD)"),
                         amount_local=-ytd_loc, amount_usd=-ytd_usd))
        rows.append(dict(base, section='cta', account_code='CTA', account_name=_("Cumulative translation adjustment"),
                         amount_local=0.0, amount_usd=S))
        return rows

    def _open(self, name, view_xmlid, domain):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': name, 'res_model': 'delta.consol.line',
                'views': [(self.env.ref(view_xmlid).id, 'pivot'), (False, 'list')],
                'domain': [('report_id', '=', self.id)] + domain}

    def action_open_group(self):
        return self._open(_("Group results (USD)"), 'delta_consolidation.view_line_pivot_group', [])

    def action_open_standalone(self):
        return self._open(_("Standalone results (own currency)"), 'delta_consolidation.view_line_pivot_local',
                          [('kind', '=', 'member')])


class DeltaConsolLine(models.Model):
    _name = 'delta.consol.line'
    _description = 'Result line of a consolidation report'
    _order = 'section, account_code'

    report_id = fields.Many2one('delta.consol.report', required=True, ondelete='cascade')
    entity_id = fields.Many2one('res.company', string="Company / eliminations")
    kind = fields.Selection([('member', 'Company'), ('elimination', 'Eliminations')])
    section = fields.Selection([
        ('income', '1 Income'), ('expense', '2 Expenses'), ('asset', '3 Assets'), ('liability', '4 Liabilities'),
        ('equity', '5 Equity'), ('result', '6 Current-year result'), ('cta', '7 Translation adjustment')])
    account_code = fields.Char()
    account_name = fields.Char()
    currency_id = fields.Many2one('res.currency', string="Own currency")
    amount_local = fields.Float(string="Amount (own currency)", digits=(16, 2))
    amount_usd = fields.Float(string="USD", digits=(16, 2))
