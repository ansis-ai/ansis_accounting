# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import AccessError


class Digest(models.Model):
    _inherit = "digest.digest"

    kpi_account_bank_cash = fields.Boolean(string="Bank & Cash")
    kpi_account_bank_cash_value = fields.Monetary(
        string="Bank & Cash Value",
        compute="_compute_kpi_account_bank_cash_value",
    )

    def _compute_kpi_account_bank_cash_value(self):
        if not self.env.user.has_group("account.group_account_readonly"):
            raise AccessError(
                _("Do not have access, skip this data for user's digest email")
            )

        _start, end, companies = self._get_kpi_compute_parameters()
        totals = dict(
            self.env["account.move.line"].sudo()._read_group(
                domain=[
                    ("company_id", "in", companies.ids),
                    ("date", "<=", end),
                    ("account_id.account_type", "=", "asset_cash"),
                    ("parent_state", "=", "posted"),
                ],
                groupby=["company_id"],
                aggregates=["balance:sum"],
            )
        )
        for record in self:
            company = record.company_id or self.env.company
            record.kpi_account_bank_cash_value = totals.get(company, 0.0)

    def _compute_kpis_actions(self, company, user):
        res = super()._compute_kpis_actions(company, user)
        menu = self.env.ref("account.menu_finance", raise_if_not_found=False)
        action = self.env.ref(
            "account.open_account_journal_dashboard_kanban", raise_if_not_found=False
        )
        if menu and action:
            res["kpi_account_bank_cash"] = (
                f"account.open_account_journal_dashboard_kanban?menu_id={menu.id}"
            )
        return res
