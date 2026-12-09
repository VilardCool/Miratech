from datetime import date
from odoo import api, models

# (code, name, account_type, reconcile, intercompany)
CHART = [
    ('101000', 'Bank', 'asset_cash', False, False),
    ('121000', 'Intercompany receivable', 'asset_receivable', True, 'trade'),
    ('122000', 'Intercompany loan receivable', 'asset_current', False, 'loan'),
    ('123000', 'Investment in subsidiaries', 'asset_non_current', False, 'capital'),
    ('201000', 'Intercompany payable', 'liability_payable', True, 'trade'),
    ('202000', 'Intercompany loan payable', 'liability_non_current', False, 'loan'),
    ('301000', 'Share capital', 'equity', False, False),
    ('302000', 'Share capital held by group', 'equity', False, 'capital'),
    ('401000', 'Sales to external clients', 'income', False, False),
    ('402000', 'Sales to group companies', 'income', False, 'trade'),
    ('501000', 'Payroll', 'expense', False, False),
    ('502000', 'Other operating costs', 'expense', False, False),
    ('503000', 'Services from group companies', 'expense', False, 'trade'),
    ('599000', 'Exchange gain / loss', 'expense', False, False),
    ('999000', 'Undistributed profits', 'equity_unaffected', False, False),
]
UAH = {1: 40.0, 2: 41.0, 3: 42.0, 4: 42.0}   # UAH per 1 USD, valid from the 1st of the month
PLN = {1: 4.0, 2: 4.0, 3: 4.1, 4: 4.1}
EOM = {1: date(2026, 1, 31), 2: date(2026, 2, 28), 3: date(2026, 3, 31)}


class DeltaDemo(models.AbstractModel):
    _name = 'delta.demo'
    _description = 'Delta Group demo data'

    @api.model
    def load(self):
        env = self.env
        if env['res.company'].search([('name', '=', 'Delta US Inc.')]):
            return True                                           # idempotent
        usd, uah, pln = (env.ref('base.%s' % c) for c in ('USD', 'UAH', 'PLN'))
        (usd | uah | pln).write({'active': True})
        Co = env['res.company']
        cons = Co.create({'name': 'Delta Group (Consolidation)', 'currency_id': usd.id, 'is_consolidation_company': True})
        us = Co.create({'name': 'Delta US Inc.', 'currency_id': usd.id, 'consolidation_company_id': cons.id})
        ua = Co.create({'name': 'Delta Ukraine LLC', 'currency_id': uah.id, 'consolidation_company_id': cons.id})
        pl = Co.create({'name': 'Delta Poland sp. z o.o.', 'currency_id': pln.id, 'consolidation_company_id': cons.id})
        allc = cons | us | ua | pl
        env.ref('base.user_admin').write({'company_ids': [(4, c.id) for c in allc]})

        # exchange rates (stored per company, as Odoo does)
        Rate = env['res.currency.rate'].sudo()
        for m in (1, 2, 3, 4):
            d = date(2026, m, 1)
            Rate.create({'name': d, 'currency_id': usd.id, 'company_id': ua.id, 'rate': 1.0 / UAH[m]})
            Rate.create({'name': d, 'currency_id': usd.id, 'company_id': pl.id, 'rate': 1.0 / PLN[m]})
            Rate.create({'name': d, 'currency_id': uah.id, 'company_id': cons.id, 'rate': UAH[m]})
            Rate.create({'name': d, 'currency_id': pln.id, 'company_id': cons.id, 'rate': PLN[m]})

        # chart of accounts and journals
        A, J = {}, {}
        for c in allc:
            for code, name, typ, rec, ic in CHART:
                A[(c.id, code)] = env['account.account'].with_company(c).create({
                    'code': code, 'name': name, 'account_type': typ, 'reconcile': rec,
                    'intercompany': ic, 'company_ids': [(6, 0, [c.id])]})
            for code, typ, acc in (('MISC', 'general', None), ('INV', 'sale', '402000'), ('BILL', 'purchase', '503000')):
                v = {'name': code, 'code': code, 'type': typ, 'company_id': c.id}
                if acc:
                    v['default_account_id'] = A[(c.id, acc)].id
                J[(c.id, code)] = env['account.journal'].with_company(c).create(v)
        transit = env['account.account'].with_company(cons).create({
            'code': '199000', 'name': 'Intercompany in transit', 'account_type': 'asset_current', 'company_ids': [(6, 0, [cons.id])]})
        cons.ic_transit_account_id = transit

        # intercompany partners: each company knows the others through its own IC accounts
        for c in (us, ua, pl):
            for o in (us, ua, pl):
                if o != c:
                    o.partner_id.with_company(c).sudo().write({
                        'property_account_receivable_id': A[(c.id, '121000')].id,
                        'property_account_payable_id': A[(c.id, '201000')].id})
        Move = env['account.move']

        def entry(c, d, ref, specs):
            lines = []
            for code, dr, cr, partner, usdamt in specs:
                v = {'account_id': A[(c.id, code)].id, 'debit': dr, 'credit': cr, 'name': ref}
                if partner:
                    v['partner_id'] = partner.partner_id.id
                if usdamt is not None:
                    v.update(currency_id=usd.id, amount_currency=usdamt)
                lines.append((0, 0, v))
            m = Move.with_company(c).create({'move_type': 'entry', 'date': d, 'ref': ref, 'company_id': c.id,
                                             'journal_id': J[(c.id, 'MISC')].id, 'line_ids': lines})
            m.action_post()

        def invoice(c, mtype, partner, d, amount, code, ref):
            m = Move.with_company(c).create({
                'move_type': mtype, 'partner_id': partner.partner_id.id, 'invoice_date': d, 'date': d, 'ref': ref,
                'journal_id': J[(c.id, 'INV' if mtype.startswith('out') else 'BILL')].id,
                'currency_id': usd.id, 'company_id': c.id,
                'invoice_line_ids': [(0, 0, {'name': ref, 'quantity': 1.0, 'price_unit': amount,
                                             'account_id': A[(c.id, code)].id, 'tax_ids': [(6, 0, [])]})]})
            m.action_post()

        d1 = date(2026, 1, 1)
        # capital and investments
        entry(us, d1, 'Share capital', [('101000', 1000000, 0, None, None), ('301000', 0, 1000000, None, None)])
        entry(us, d1, 'Investment in Delta Ukraine', [('123000', 100000, 0, ua, None), ('101000', 0, 100000, None, None)])
        entry(us, d1, 'Investment in Delta Poland', [('123000', 100000, 0, pl, None), ('101000', 0, 100000, None, None)])
        entry(ua, d1, 'Share capital (UAH 4,000,000)', [('101000', 4000000, 0, None, None), ('302000', 0, 4000000, us, None)])
        entry(pl, d1, 'Share capital (PLN 400,000)', [('101000', 400000, 0, None, None), ('302000', 0, 400000, us, None)])
        # loan US -> Ukraine, 15 January, USD 200,000
        d = date(2026, 1, 15)
        entry(us, d, 'Loan to Delta Ukraine', [('122000', 200000, 0, ua, None), ('101000', 0, 200000, None, None)])
        entry(ua, d, 'Loan from Delta US', [('101000', 8000000, 0, None, None), ('202000', 0, 8000000, us, -200000)])
        # monthly intercompany invoices
        ua_inv, pl_inv = {1: 40000, 2: 45000, 3: 50000}, {1: 20000, 2: 22000, 3: 25000}
        for m in (1, 2, 3):
            d = EOM[m]
            invoice(ua, 'out_invoice', us, d, ua_inv[m], '402000', 'UA-%02d engineering' % m)
            invoice(pl, 'out_invoice', us, d, pl_inv[m], '402000', 'PL-%02d design' % m)
            if m < 3:
                invoice(us, 'in_invoice', ua, d, ua_inv[m], '503000', 'UA-%02d engineering' % m)
            invoice(us, 'in_invoice', pl, d, pl_inv[m], '503000', 'PL-%02d design' % m)
        invoice(us, 'in_invoice', ua, date(2026, 4, 2), 50000, '503000', 'UA-03 engineering')   # booked 2 April
        # partial credit note on the February Poland invoice
        d = date(2026, 3, 10)
        invoice(pl, 'out_refund', us, d, 2000, '402000', 'PL-02 credit note')
        invoice(us, 'in_refund', pl, d, 2000, '503000', 'PL-02 credit note')
        # payment US -> Poland: US 31 March, Poland 1 April
        entry(us, date(2026, 3, 31), 'Payment to Delta Poland', [('201000', 30000, 0, pl, None), ('101000', 0, 30000, None, None)])
        entry(pl, date(2026, 4, 1), 'Payment from Delta US', [('101000', 123000, 0, None, None), ('121000', 0, 123000, us, -30000)])
        # external sales and costs
        for m in (1, 2, 3):
            d = EOM[m]
            entry(us, d, 'External sales / costs', [
                ('101000', 150000 + 10000 * (m - 1), 0, None, None), ('401000', 0, 150000 + 10000 * (m - 1), None, None),
                ('501000', 30000, 0, None, None), ('502000', 20000, 0, None, None), ('101000', 0, 50000, None, None)])
            entry(ua, d, 'External sales / costs', [
                ('101000', 5000 * UAH[m], 0, None, None), ('401000', 0, 5000 * UAH[m], None, None),
                ('501000', 30000 * UAH[m], 0, None, None), ('101000', 0, 30000 * UAH[m], None, None)])
            entry(pl, d, 'External sales / costs', [
                ('101000', 100000 * PLN[m], 0, None, None), ('401000', 0, 100000 * PLN[m], None, None),
                ('501000', 40000 * PLN[m], 0, None, None), ('101000', 0, 40000 * PLN[m], None, None)])
        # month-end revaluation of USD intercompany balances in the UAH and PLN books (standalone books)
        for m, rates in ((1, (UAH, PLN)), (2, (UAH, PLN)), (3, (UAH, PLN))):
            for c, tab in ((ua, UAH), (pl, PLN)):
                for code in ('121000', '122000', '201000', '202000'):
                    lines = env['account.move.line'].search([
                        ('account_id', '=', A[(c.id, code)].id), ('parent_state', '=', 'posted'), ('date', '<=', EOM[m])])
                    if not lines:
                        continue
                    usd_sum = sum(l.amount_currency for l in lines if l.currency_id == usd)
                    diff = round(usd_sum * tab[m] - sum(lines.mapped('balance')), 2)
                    if abs(diff) >= 0.005:
                        entry(c, EOM[m], 'FX revaluation %s' % code, [
                            (code, max(diff, 0), max(-diff, 0), None, None),
                            ('599000', max(-diff, 0), max(diff, 0), None, None)])
        return True
