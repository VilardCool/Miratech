from odoo import fields, models


class AccountAccount(models.Model):
    _inherit = 'account.account'

    intercompany = fields.Selection(
        [('trade', 'Intercompany trade (invoices, credit notes, payments)'),
         ('loan', 'Intercompany loan'),
         ('capital', 'Investment / subsidiary share capital')],
        string="Intercompany type",
        help="Balances on these accounts that are held against another group company are removed "
             "from the group view. The same account code must exist in the consolidation company.")
