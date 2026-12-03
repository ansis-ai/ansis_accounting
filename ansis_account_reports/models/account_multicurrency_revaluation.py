# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models


REVALUATION_ACCOUNT_TYPES = (
    "asset_receivable",
    "liability_payable",
    "asset_cash",
    "asset_current",
    "asset_non_current",
    "asset_prepayments",
    "liability_current",
    "liability_non_current",
    "liability_credit_card",
)


class ResCompany(models.Model):
    _inherit = "res.company"

    account_revaluation_journal_id = fields.Many2one(
        "account.journal",
        string="Currency Revaluation Journal",
        domain="[('type', '=', 'general'), ('company_id', '=', id)]",
    )
    account_revaluation_expense_account_id = fields.Many2one(
        "account.account",
        string="Unrealized FX Loss Account",
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost'))]",
    )
    account_revaluation_income_account_id = fields.Many2one(
        "account.account",
        string="Unrealized FX Gain Account",
        domain="[('account_type', 'in', ('income', 'income_other'))]",
    )


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    account_revaluation_journal_id = fields.Many2one(
        related="company_id.account_revaluation_journal_id",
        readonly=False,
    )
    account_revaluation_expense_account_id = fields.Many2one(
        related="company_id.account_revaluation_expense_account_id",
        readonly=False,
    )
    account_revaluation_income_account_id = fields.Many2one(
        related="company_id.account_revaluation_income_account_id",
        readonly=False,
    )


class AnsisMulticurrencyRevaluationReportHandler(models.AbstractModel):
    """Unrealized foreign currency revaluation report handler."""

    _name = "ansis.multicurrency.revaluation.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Multicurrency Revaluation Report Handler"

    def _get_custom_buttons(self, report, options):
        return [
            {
                "key": "create_adjustment",
                "name": _("Adjustment Entry"),
                "primary": True,
            }
        ]

    def _compute_revaluation_rows(self, report, options):
        period = options["column_groups"][0]
        as_of = (
            fields.Date.to_date(period.get("date_to"))
            if period.get("date_to")
            else fields.Date.context_today(self)
        )
        company = self.env["res.company"].browse(
            options["company_ids"][0] if options.get("company_ids") else self.env.company.id
        )
        comp_curr = company.currency_id
        overrides = options.get("currency_rates") or {}

        states = ("posted", "draft") if options.get("all_entries") else ("posted",)
        dom = [
            ("company_id", "=", company.id),
            ("parent_state", "in", states),
            ("display_type", "not in", ("line_section", "line_note")),
            ("date", "<=", as_of),
            ("currency_id", "!=", False),
            ("currency_id", "!=", comp_curr.id),
            ("account_id.account_type", "in", REVALUATION_ACCOUNT_TYPES),
        ]
        if options.get("selected_journal_ids"):
            dom.append(("journal_id", "in", options["selected_journal_ids"]))
        if options.get("selected_partner_ids"):
            dom.append(("partner_id", "in", options["selected_partner_ids"]))

        amls = self.env["account.move.line"].search(dom, order="currency_id asc, account_id asc")
        grouped = {}
        for aml in amls:
            is_reconcilable = aml.account_id.account_type in ("asset_receivable", "liability_payable")
            if is_reconcilable:
                if aml.reconciled:
                    continue
                amt_curr = aml.amount_residual_currency
                amt_comp = aml.amount_residual
            else:
                amt_curr = aml.amount_currency
                amt_comp = aml.balance

            if aml.currency_id.is_zero(amt_curr) and comp_curr.is_zero(amt_comp):
                continue

            key = (aml.currency_id.id, aml.account_id.id)
            bucket = grouped.setdefault(
                key,
                {
                    "currency": aml.currency_id,
                    "account": aml.account_id,
                    "balance_currency": 0.0,
                    "balance_operation": 0.0,
                },
            )
            bucket["balance_currency"] += amt_curr
            bucket["balance_operation"] += amt_comp

        rows = []
        for (_cid, _aid), data in grouped.items():
            curr = data["currency"]
            amt_curr = curr.round(data["balance_currency"])
            bal_op = comp_curr.round(data["balance_operation"])
            if curr.is_zero(amt_curr) and comp_curr.is_zero(bal_op):
                continue

            custom_rate = overrides.get(str(curr.id)) or overrides.get(curr.id)
            if custom_rate:
                bal_curr = comp_curr.round(amt_curr / float(custom_rate))
            else:
                bal_curr = comp_curr.round(
                    curr._convert(amt_curr, comp_curr, company, as_of)
                )
            adj = comp_curr.round(bal_curr - bal_op)
            rows.append(
                {
                    "currency": curr,
                    "account": data["account"],
                    "balance_currency": amt_curr,
                    "balance_operation": bal_op,
                    "balance_current": bal_curr,
                    "adjustment": adj,
                }
            )
        return rows, as_of, company

    def _dynamic_lines_generator(self, report, options):
        rows, _as_of, company = self._compute_revaluation_rows(report, options)
        search_q = (options.get("search") or "").lower()
        unfold_all = bool(options.get("unfold_all"))
        unfolded_set = set(options.get("unfolded_lines") or [])

        by_currency = {}
        for row in rows:
            cid = row["currency"].id
            entry = by_currency.setdefault(
                cid,
                {
                    "currency": row["currency"],
                    "items": [],
                    "balance_currency": 0.0,
                    "balance_operation": 0.0,
                    "balance_current": 0.0,
                    "adjustment": 0.0,
                },
            )
            acct_label = f"{row['account'].code or ''} {row['account'].name}".lower()
            if search_q and search_q not in row["currency"].name.lower() and search_q not in acct_label:
                continue
            entry["items"].append(row)
            entry["balance_currency"] += row["balance_currency"]
            entry["balance_operation"] += row["balance_operation"]
            entry["balance_current"] += row["balance_current"]
            entry["adjustment"] += row["adjustment"]

        lines = []
        tot_op = 0.0
        tot_cur = 0.0
        tot_adj = 0.0

        for cid in sorted(by_currency.keys(), key=lambda i: by_currency[i]["currency"].name):
            cdata = by_currency[cid]
            if not cdata["items"]:
                continue
            curr = cdata["currency"]
            tot_op += cdata["balance_operation"]
            tot_cur += cdata["balance_current"]
            tot_adj += cdata["adjustment"]

            curr_key = f"fx_curr:{curr.id}"
            is_unfolded = unfold_all or (curr_key in unfolded_set)

            cols = []
            for c in options["columns"]:
                lbl = c["expression_label"]
                if lbl == "balance_currency":
                    col = self._make_col(report, cdata["balance_currency"], c)
                    col["name"] = f"{cdata['balance_currency']:,.2f} {curr.name}"
                    cols.append(col)
                elif lbl in ("balance_operation", "balance_current", "adjustment"):
                    cols.append(self._make_col(report, cdata[lbl], c))
                else:
                    cols.append(self._make_col(report, 0.0, c))

            lines.append(
                self._make_line(
                    curr_key,
                    curr.name,
                    cols,
                    level=0,
                    unfoldable=True,
                    unfolded=is_unfolded,
                )
            )

            if is_unfolded:
                for row in sorted(cdata["items"], key=lambda r: r["account"].code or ""):
                    acct = row["account"]
                    sub_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl == "balance_currency":
                            col = self._make_col(report, row["balance_currency"], c)
                            col["name"] = f"{row['balance_currency']:,.2f} {curr.name}"
                            sub_cols.append(col)
                        elif lbl in ("balance_operation", "balance_current", "adjustment"):
                            sub_cols.append(self._make_col(report, row[lbl], c))
                        else:
                            sub_cols.append(self._make_col(report, 0.0, c))
                    lines.append(
                        self._make_line(
                            f"fx_acct:{curr.id}:{acct.id}",
                            f"{acct.code or ''} {acct.name}".strip(),
                            sub_cols,
                            level=1,
                            parent_id=curr_key,
                        )
                    )

        tot_cols = []
        for c in options["columns"]:
            lbl = c["expression_label"]
            if lbl == "balance_currency":
                tot_cols.append(self._make_str_col("", c))
            elif lbl == "balance_operation":
                tot_cols.append(self._make_col(report, tot_op, c))
            elif lbl == "balance_current":
                tot_cols.append(self._make_col(report, tot_cur, c))
            elif lbl == "adjustment":
                tot_cols.append(self._make_col(report, tot_adj, c))
            else:
                tot_cols.append(self._make_col(report, 0.0, c))
        lines.append(self._make_line("fx_total", _("Total Adjustments"), tot_cols, level=0))
        return lines

    def _button_create_adjustment(self, report, options):
        rows, as_of, company = self._compute_revaluation_rows(report, options)
        wizard_lines = [
            (
                0,
                0,
                {
                    "account_id": r["account"].id,
                    "currency_id": r["currency"].id,
                    "balance_currency": r["balance_currency"],
                    "balance_operation": r["balance_operation"],
                    "balance_current": r["balance_current"],
                    "adjustment": r["adjustment"],
                },
            )
            for r in rows
            if not company.currency_id.is_zero(r["adjustment"])
        ]
        default_journal = company.account_revaluation_journal_id or self.env["account.journal"].search(
            [("company_id", "=", company.id), ("type", "=", "general")],
            limit=1,
        )
        default_exp = company.account_revaluation_expense_account_id or self.env["account.account"].search(
            [("company_ids", "parent_of", company.id), ("account_type", "in", ("expense", "expense_direct_cost"))],
            limit=1,
        )
        default_inc = company.account_revaluation_income_account_id or self.env["account.account"].search(
            [("company_ids", "parent_of", company.id), ("account_type", "in", ("income", "income_other"))],
            limit=1,
        )
        wiz = self.env["account.multicurrency.revaluation.wizard"].create(
            {
                "company_id": company.id,
                "date": as_of,
                "reversal_date": as_of + timedelta(days=1),
                "journal_id": default_journal.id if default_journal else False,
                "expense_provision_account_id": default_exp.id if default_exp else False,
                "income_provision_account_id": default_inc.id if default_inc else False,
                "line_ids": wizard_lines,
            }
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Unrealized Currency Revaluation"),
            "res_model": "account.multicurrency.revaluation.wizard",
            "res_id": wiz.id,
            "view_mode": "form",
            "target": "new",
        }
