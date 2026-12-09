from datetime import date
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

IC_CODES = ('121000', '122000', '123000', '201000', '202000', '302000', '402000', '503000')


@tagged('post_install', '-at_install')
class TestConsolidation(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['delta.demo'].load()            # no-op when the demo data is already installed
        Co = cls.env['res.company']
        cls.cons = Co.search([('name', '=', 'Delta Group (Consolidation)')])
        cls.us = Co.search([('name', '=', 'Delta US Inc.')])
        cls.ua = Co.search([('name', '=', 'Delta Ukraine LLC')])
        cls.pl = Co.search([('name', '=', 'Delta Poland sp. z o.o.')])

    def report(self, month, scope='ytd'):
        rep = self.env['delta.consol.report'].create(
            {'company_id': self.cons.id, 'month': date(2026, month, 1), 'scope': scope})
        rep.action_compute()
        return rep

    def amt(self, rep, code=None, section=None, entity=None, kind=None, field='amount_usd'):
        ls = rep.line_ids.filtered(lambda l: (not code or l.account_code == code) and (not section or l.section == section)
                                   and (not entity or l.entity_id == entity) and (not kind or l.kind == kind))
        return sum(ls.mapped(field))

    # ---- group figures: only outside clients -------------------------------------------------------
    def test_group_march_external_only(self):
        rep = self.report(3)
        self.assertAlmostEqual(self.amt(rep, section='income'), 480000 + 15000 + 300000, delta=0.01)
        costs = self.amt(rep, '501000') + self.amt(rep, '502000')
        self.assertAlmostEqual(costs, -(90000 + 60000 + 90000 + 120000), delta=0.01)   # US payroll+other, UA, PL
        # exchange loss that stays in the group (UAH -160,000 Feb, -115,000 Mar; PLN +4,200 Mar)
        fx = self.amt(rep, '599000')
        self.assertAlmostEqual(fx, -(3902.44 + 2738.10 - 1024.39), delta=0.05)
        self.assertAlmostEqual(rep.net_profit, 795000 - 360000 + fx, delta=0.01)

    def test_no_intercompany_left_and_balance_sheet_balances(self):
        for month in (1, 2, 3, 4):
            rep = self.report(month)
            self.assertAlmostEqual(rep.ic_left, 0.0, delta=0.05, msg='IC left in month %s' % month)
            self.assertAlmostEqual(rep.bs_check, 0.0, delta=0.05, msg='BS check month %s' % month)
            for code in IC_CODES:
                self.assertAlmostEqual(self.amt(rep, code), 0.0, delta=0.05, msg='%s month %s' % (code, month))

    # ---- standalone books are untouched ------------------------------------------------------------
    def test_standalone_books_are_real(self):
        rep = self.report(3)
        self.assertAlmostEqual(self.amt(rep, '402000', entity=self.ua, field='amount_usd'), 135000, delta=0.01)
        self.assertAlmostEqual(self.amt(rep, '402000', entity=self.ua, field='amount_local'), 5545000, delta=0.01)
        self.assertAlmostEqual(self.amt(rep, '402000', entity=self.pl, field='amount_usd'), 65000, delta=0.01)  # after credit note
        self.assertAlmostEqual(self.amt(rep, '401000', entity=self.pl, field='amount_local'), 1210000, delta=0.01)
        self.assertAlmostEqual(self.amt(rep, '503000', entity=self.us, field='amount_usd'), -150000, delta=0.01)
        # the eliminations live in the consolidation company only
        elim_journal = self.env['account.journal'].search([('code', '=', 'ELIM')])
        self.assertEqual(elim_journal.company_id, self.cons)
        self.assertFalse(self.env['account.move'].search([
            ('company_id', 'in', (self.us | self.ua | self.pl).ids), ('journal_id', '=', elim_journal.id)]))

    # ---- timing differences ------------------------------------------------------------------------
    def test_cutoff_and_in_transit(self):
        mar = self.report(3)
        # Ukraine invoiced 50,000 on 31 March, Delta US has not booked it: only Ukraine's side is removed
        self.assertAlmostEqual(self.amt(mar, '402000', entity=self.cons), -200000, delta=0.01)
        self.assertAlmostEqual(self.amt(mar, '503000', entity=self.cons), 150000, delta=0.01)
        # payment sent 31 March, not yet received by Poland: cash in transit
        self.assertAlmostEqual(mar.in_transit, 30000, delta=0.01)
        apr = self.report(4)
        self.assertAlmostEqual(self.amt(apr, '503000', entity=self.us), -200000, delta=0.01)   # US books it 2 April
        self.assertAlmostEqual(self.amt(apr, '503000', entity=self.cons), 200000, delta=0.01)
        self.assertAlmostEqual(apr.in_transit, 0.0, delta=0.01)

    def test_loan_and_investments_eliminated(self):
        rep = self.report(1)
        self.assertAlmostEqual(self.amt(rep, '122000', entity=self.us), 200000, delta=0.01)
        self.assertAlmostEqual(self.amt(rep, '202000', entity=self.ua), 200000, delta=0.01)
        for code in ('122000', '202000', '123000', '302000'):
            self.assertAlmostEqual(self.amt(rep, code), 0.0, delta=0.01)

    # ---- the auditor's entry -----------------------------------------------------------------------
    def test_elimination_entry_is_openable(self):
        self.report(3)
        elim = self.env['delta.elimination'].search([('company_id', '=', self.cons.id), ('month', '=', date(2026, 3, 1))])
        move = elim.move_id
        self.assertEqual(move.state, 'posted')
        self.assertEqual(move.company_id, self.cons)
        self.assertEqual(move.date, date(2026, 3, 31))
        self.assertAlmostEqual(sum(move.line_ids.mapped('balance')), 0.0, delta=0.001)
        self.assertTrue(all(l.partner_id for l in move.line_ids if l.account_id != self.cons.ic_transit_account_id))
        self.assertIn('Delta Ukraine', ' '.join(move.line_ids.mapped('name')))

    def test_generation_is_idempotent_and_lock_detects_changes(self):
        Elim = self.env['delta.elimination']
        first = Elim.generate(self.cons, date(2026, 3, 1))
        move_id = first.move_id.id
        self.assertEqual(Elim.generate(self.cons, date(2026, 3, 1)).move_id.id, move_id)
        first.action_lock()
        acc = lambda c: self.env['account.account'].with_company(self.us).search([('code', '=', c), ('company_ids', 'in', self.us.id)])
        self.env['account.move'].with_company(self.us).create({
            'move_type': 'entry', 'date': date(2026, 3, 15), 'company_id': self.us.id,
            'journal_id': self.env['account.journal'].search([('company_id', '=', self.us.id), ('code', '=', 'MISC')]).id,
            'line_ids': [(0, 0, {'account_id': acc('503000').id, 'debit': 1000.0, 'partner_id': self.pl.partner_id.id}),
                         (0, 0, {'account_id': acc('201000').id, 'credit': 1000.0, 'partner_id': self.pl.partner_id.id})]}).action_post()
        with self.assertRaises(UserError):
            Elim.generate(self.cons, date(2026, 3, 1))
        first.action_unlock()
        self.assertNotEqual(Elim.generate(self.cons, date(2026, 3, 1)).move_id.id, move_id)
