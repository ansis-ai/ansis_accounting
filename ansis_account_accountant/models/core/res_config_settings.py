# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    fiscalyear_last_day = fields.Integer(
        related="company_id.fiscalyear_last_day",
        readonly=False,
    )
    fiscalyear_last_month = fields.Selection(
        related="company_id.fiscalyear_last_month",
        readonly=False,
    )
    group_fiscal_year = fields.Boolean(
        string="Fiscal Years",
        implied_group="ansis_account_accountant.group_fiscal_year",
    )
    anglo_saxon_accounting = fields.Boolean(
        related="company_id.anglo_saxon_accounting",
        readonly=False,
    )
    invoicing_switch_threshold = fields.Date(
        related="company_id.invoicing_switch_threshold",
        readonly=False,
    )

    def action_open_fiscal_years(self):
        return self.env["ir.actions.actions"]._for_xml_id(
            "ansis_account_accountant.action_account_fiscal_year"
        )
