# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    invoicing_switch_threshold = fields.Date(
        string="Invoicing Switch Threshold",
        help=(
            "Every payment and invoice before this date will be ignored "
            "from accounting operations if configured."
        ),
    )

    def compute_fiscalyear_dates(self, current_date):
        """Return fiscal year date range, honoring custom account.fiscal.year records."""
        self.ensure_one()
        FiscalYear = self.env["account.fiscal.year"]
        matching_fy = FiscalYear.search(
            [
                ("company_id", "=", self.id),
                ("date_from", "<=", current_date),
                ("date_to", ">=", current_date),
            ],
            limit=1,
        )
        if matching_fy:
            return {
                "date_from": matching_fy.date_from,
                "date_to": matching_fy.date_to,
                "record": matching_fy,
            }

        res = super().compute_fiscalyear_dates(current_date)
        date_from = res["date_from"]
        date_to = res["date_to"]

        # Clamp computed dates so they never overlap adjacent custom fiscal years.
        prev_fy = FiscalYear.search(
            [
                ("company_id", "=", self.id),
                ("date_to", "<", current_date),
                ("date_to", ">=", date_from),
            ],
            order="date_to desc",
            limit=1,
        )
        if prev_fy:
            date_from = prev_fy.date_to + timedelta(days=1)

        next_fy = FiscalYear.search(
            [
                ("company_id", "=", self.id),
                ("date_from", ">", current_date),
                ("date_from", "<=", date_to),
            ],
            order="date_from asc",
            limit=1,
        )
        if next_fy:
            date_to = next_fy.date_from - timedelta(days=1)

        return {"date_from": date_from, "date_to": date_to}
