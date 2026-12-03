# -*- coding: utf-8 -*-
from odoo import fields, models


class AnsisBalanceSheetReportHandler(models.AbstractModel):
    _name = "ansis.balance.sheet.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Balance Sheet Custom Handler"

    def compute_current_year_earnings(self, options, period, expr):
        """Compute current fiscal year net profit/loss up to period date_to.

        Returns positive for net profit (credit balance in Equity) and negative for net loss.
        """
        d_to = (
            fields.Date.to_date(period.get("date_to"))
            if period.get("date_to")
            else fields.Date.context_today(self)
        )
        company = self.env["res.company"].browse(options["company_ids"][0])
        fy = company.compute_fiscalyear_dates(d_to)
        fy_period = {
            "date_from": fy["date_from"].isoformat(),
            "date_to": d_to.isoformat(),
        }
        domain = self.env["account.report"]._get_period_domain(
            options, fy_period, "strict_range"
        )
        domain += [
            (
                "account_id.account_type",
                "in",
                (
                    "income",
                    "income_other",
                    "expense",
                    "expense_direct_cost",
                    "expense_depreciation",
                ),
            )
        ]
        agg = self.env["account.move.line"]._read_group(
            domain=domain, aggregates=["balance:sum"]
        )
        # Income has credit (<0) balance, expenses have debit (>0) balance -> negate for equity sign
        net_profit = -float(agg[0][0] or 0.0) if agg else 0.0
        return net_profit, domain
