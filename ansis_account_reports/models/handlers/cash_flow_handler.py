# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, fields, models


class AnsisCashFlowReportHandler(models.AbstractModel):
    _name = "ansis.cash.flow.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Cash Flow Statement Report Handler"

    def _compute_cash_flow_buckets(self, report, options, period):
        """Classify cash movements in posted liquidity journal entries by counterpart account type."""
        Aml = self.env["account.move.line"]
        d_from = fields.Date.to_date(period.get("date_from")) if period.get("date_from") else None
        d_to = fields.Date.to_date(period.get("date_to")) if period.get("date_to") else fields.Date.context_today(self)

        # Opening cash balance before d_from
        open_dom = report._get_period_domain(
            options,
            {"date_to": (d_from - timedelta(days=1)).isoformat()} if d_from else {"date_to": d_to.isoformat()},
            "from_beginning",
        )
        if not d_from:
            opening_cash = 0.0
        else:
            open_agg = Aml._read_group(
                domain=open_dom + [("account_id.account_type", "=", "asset_cash")],
                aggregates=["balance:sum"],
            )
            opening_cash = float(open_agg[0][0] or 0.0) if open_agg else 0.0

        # Period cash lines
        period_dom = report._get_period_domain(options, period, "strict_range")
        cash_lines = Aml.search(period_dom + [("account_id.account_type", "=", "asset_cash")])
        cash_move_ids = cash_lines.mapped("move_id").ids

        buckets = {
            "opening": opening_cash,
            "operating_receipts": 0.0,
            "operating_payments": 0.0,
            "operating_other": 0.0,
            "investing": 0.0,
            "financing": 0.0,
        }

        if cash_move_ids:
            # Inspect non-cash counterpart lines on moves involving cash/bank accounts.
            # A positive cash receipt corresponds to negative (credit) counterpart lines, so we negate counterpart balance.
            counterparts = Aml.search(
                [
                    ("move_id", "in", cash_move_ids),
                    ("account_id.account_type", "!=", "asset_cash"),
                    ("display_type", "not in", ("line_section", "line_note")),
                ]
            )
            for line in counterparts:
                cash_impact = -line.balance
                atype = line.account_id.account_type
                if atype == "asset_receivable":
                    buckets["operating_receipts"] += cash_impact
                elif atype == "liability_payable":
                    buckets["operating_payments"] += cash_impact
                elif atype in ("asset_fixed", "asset_non_current"):
                    buckets["investing"] += cash_impact
                elif atype in (
                    "liability_non_current",
                    "equity",
                    "equity_unaffected",
                ):
                    buckets["financing"] += cash_impact
                else:
                    buckets["operating_other"] += cash_impact

        buckets["operating_total"] = (
            buckets["operating_receipts"]
            + buckets["operating_payments"]
            + buckets["operating_other"]
        )
        buckets["net_increase"] = (
            buckets["operating_total"] + buckets["investing"] + buckets["financing"]
        )
        buckets["closing"] = buckets["opening"] + buckets["net_increase"]
        return buckets

    def _dynamic_lines_generator(self, report, options):
        per_group = {
            grp["key"]: self._compute_cash_flow_buckets(report, options, grp)
            for grp in options["column_groups"]
        }

        row_specs = [
            ("cf_opening", _("Cash and cash equivalents, beginning of period"), "opening", 0, False),
            ("cf_operating", _("Operating Activities"), "operating_total", 0, False),
            ("cf_op_rec", _("Cash received from operating activities (Receivables)"), "operating_receipts", 2, True),
            ("cf_op_pay", _("Cash paid for operating activities (Payables)"), "operating_payments", 2, True),
            ("cf_op_oth", _("Other operating cash flows"), "operating_other", 2, True),
            ("cf_investing", _("Investing Activities"), "investing", 0, True),
            ("cf_financing", _("Financing Activities"), "financing", 0, True),
            ("cf_net", _("Net increase (decrease) in cash and cash equivalents"), "net_increase", 0, False),
            ("cf_closing", _("Cash and cash equivalents, closing balance"), "closing", 0, False),
        ]

        lines = []
        for line_id, label, key, level, auditable in row_specs:
            cols = []
            for col_meta in options["columns"]:
                if col_meta.get("is_growth"):
                    v0 = per_group["period_0"][key]
                    v1 = per_group["period_1"][key]
                    gval = ((v0 - v1) / abs(v1) * 100.0) if v1 else 0.0
                    cols.append(self._make_col(report, gval, col_meta, auditable=False))
                else:
                    val = per_group[col_meta["column_group_key"]][key]
                    cols.append(self._make_col(report, val, col_meta, auditable=auditable))
            lines.append(self._make_line(line_id, label, cols, level=level))
        return lines

    def _get_audit_domain(self, report, options, line_key, period, expression_label=None):
        dom = report._get_period_domain(options, period, "strict_range")
        if line_key in ("cf_op_rec", "cf_op_pay", "cf_op_oth", "cf_investing", "cf_financing"):
            cash_moves = self.env["account.move.line"].search(
                dom + [("account_id.account_type", "=", "asset_cash")]
            ).mapped("move_id").ids
            type_map = {
                "cf_op_rec": ("asset_receivable",),
                "cf_op_pay": ("liability_payable",),
                "cf_investing": ("asset_fixed", "asset_non_current"),
                "cf_financing": ("liability_non_current", "equity", "equity_unaffected"),
            }
            sub_dom = [("move_id", "in", cash_moves)]
            if line_key in type_map:
                sub_dom.append(("account_id.account_type", "in", type_map[line_key]))
            else:
                sub_dom.append(("account_id.account_type", "!=", "asset_cash"))
            return sub_dom
        return dom + [("account_id.account_type", "=", "asset_cash")]
