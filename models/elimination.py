import hashlib
from dateutil.relativedelta import relativedelta
from collections import defaultdict
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class DeltaElimination(models.Model):
    _name = 'delta.elimination'
    _description = 'Intercompany elimination (one posted entry per month)'
    _order = 'month desc'
    _sql_constraints = [('uniq', 'unique(company_id, month)', 'One elimination per month and consolidation company.')]

    name = fields.Char(compute='_compute_name')
    company_id = fields.Many2one('res.company', required=True, domain=[('is_consolidation_company', '=', True)])
    month = fields.Date(required=True)
    move_id = fields.Many2one('account.move', readonly=True, string="Elimination entry")
    signature = fields.Char(readonly=True)
    line_ids = fields.One2many(related='move_id.line_ids', string="Entry lines", readonly=True)
    state = fields.Selection([('posted', 'Posted'), ('locked', 'Locked (reviewed)')], default='posted', required=True)

    @api.depends('month')
    def _compute_name(self):
        for r in self:
            r.name = 'ELIM %s' % (r.month.strftime('%Y-%m') if r.month else '')

    @api.model
    def _compute_items(self, consol, month):
        """Activity of the month on intercompany accounts, per (account code, partner, member), in group
        currency, reversed. Returns (items, transit); items = sorted (code, partner_id, member_id, debit_positive)."""
        usd = consol.currency_id
        d_from, d_to = month, month + relativedelta(months=1, days=-1)
        sums = defaultdict(float)
        Line = self.env['account.move.line'].sudo()
        for m in consol.consolidation_member_ids:
            lines = Line.with_company(m).search([
                ('company_id', '=', m.id), ('parent_state', '=', 'posted'),
                ('date', '>=', d_from), ('date', '<=', d_to), ('account_id.intercompany', '!=', False)])
            for l in lines:
                role = l.account_id.intercompany
                if m.currency_id == usd:
                    amt = l.balance
                elif role in ('trade', 'loan'):
                    # only the amount agreed in group currency; revaluation lines are exchange differences and stay
                    amt = l.amount_currency if l.currency_id == usd else 0.0
                else:
                    amt = m.currency_id._convert(l.balance, usd, consol, l.date)
                sums[(l.account_id.code, l.partner_id.id, m.id)] += amt
        items = sorted((c, p, m, usd.round(-a)) for (c, p, m), a in sums.items() if abs(a) >= 0.005)
        transit = usd.round(-sum(i[3] for i in items))
        return items, transit

    @api.model
    def _signature(self, items, transit):
        return hashlib.sha1(repr((items, transit)).encode()).hexdigest()

    def _create_move(self, consol, month, items, transit):
        Acc = self.env['account.account'].sudo()

        def acct(code):
            a = Acc.with_company(consol).search([('code', '=', code), ('company_ids', 'in', consol.id)], limit=1)
            if not a:
                raise UserError(_("The consolidation company has no account %s.", code))
            return a
        lines = []
        for code, pid, mid, amt in items:
            member, partner = self.env['res.company'].browse(mid), self.env['res.partner'].browse(pid)
            lines.append((0, 0, {
                'account_id': acct(code).id, 'partner_id': pid or False,
                'name': _("Eliminate %(m)s %(c)s with %(p)s", m=member.name, c=code, p=partner.name or '-'),
                'debit': amt if amt > 0 else 0.0, 'credit': -amt if amt < 0 else 0.0}))
        if abs(transit) >= 0.005:
            if not consol.ic_transit_account_id:
                raise UserError(_("Set the intercompany in-transit account on %s.", consol.name))
            lines.append((0, 0, {
                'account_id': consol.ic_transit_account_id.id, 'name': _("Intercompany in transit (timing difference)"),
                'debit': max(transit, 0.0), 'credit': max(-transit, 0.0)}))
        Journal = self.env['account.journal'].sudo()
        journal = Journal.search([('company_id', '=', consol.id), ('code', '=', 'ELIM')], limit=1) or \
            Journal.create({'name': 'Eliminations', 'code': 'ELIM', 'type': 'general', 'company_id': consol.id})
        move = self.env['account.move'].sudo().with_company(consol).create({
            'move_type': 'entry', 'journal_id': journal.id, 'company_id': consol.id,
            'date': month + relativedelta(months=1, days=-1), 'ref': 'ELIM %s' % month.strftime('%Y-%m'),
            'line_ids': lines})
        move.action_post()
        return move

    @api.model
    def generate(self, consol, month):
        """Idempotent: unchanged source -> nothing happens; changed source -> entry is replaced,
        unless the month was locked, in which case the user is told the lock is stale."""
        month = month.replace(day=1)
        items, transit = self._compute_items(consol, month)
        sig = self._signature(items, transit)
        rec = self.search([('company_id', '=', consol.id), ('month', '=', month)])
        if rec and rec.signature == sig:
            return rec
        if rec and rec.state == 'locked':
            raise UserError(_("Elimination %s is locked but the underlying transactions changed. "
                              "Unlock it to regenerate.", rec.name))
        if rec and rec.move_id:
            mv = rec.move_id.sudo()
            if mv.state == 'posted':
                mv.button_draft()
            mv.unlink()
        if not items:
            rec.unlink()
            return self.browse()
        move = self._create_move(consol, month, items, transit)
        vals = {'move_id': move.id, 'signature': sig}
        if rec:
            rec.write(vals)
            return rec
        return self.create(dict(vals, company_id=consol.id, month=month))

    @api.model
    def generate_range(self, consol, month):
        month = month.replace(day=1)
        for i in range(month.month):
            self.generate(consol, month.replace(month=1) + relativedelta(months=i))

    def action_lock(self):
        self.write({'state': 'locked'})

    def action_unlock(self):
        self.write({'state': 'posted'})
