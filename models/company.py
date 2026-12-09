from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    is_consolidation_company = fields.Boolean(
        help="Holds the elimination entries and defines the group currency. It has no operations of its own.")
    consolidation_company_id = fields.Many2one(
        'res.company', string="Consolidated into", domain=[('is_consolidation_company', '=', True)])
    consolidation_member_ids = fields.One2many('res.company', 'consolidation_company_id', string="Group members")
    ic_transit_account_id = fields.Many2one(
        'account.account', string="Intercompany in-transit account",
        help="Account (in the consolidation company) that receives the timing difference of each elimination entry.")
