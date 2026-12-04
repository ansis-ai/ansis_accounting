# -*- coding: utf-8 -*-
import ast
from datetime import date, timedelta
import io
import operator
import re

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.osv import expression
from odoo.tools import SQL, date_utils

try:
    import xlsxwriter
except ImportError:
    xlsxwriter = None


SAFE_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: lambda a, b: a / b if b else 0.0,
}

SAFE_UNARYOPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


class AccountReport(models.Model):
    _inherit = "account.report"

    custom_handler_model_id = fields.Many2one(
        "ir.model",
        string="Custom Handler Model",
        domain="[('transient', '=', False)]",
        ondelete="set null",
    )
    custom_handler_model_name = fields.Char(
        string="Custom Handler Model Name",
        related="custom_handler_model_id.model",
        store=True,
        readonly=True,
    )

    # -------------------------------------------------------------------------
    # OPTIONS & DATE PERIODS
    # -------------------------------------------------------------------------

    def _get_dates_period(self, date_from, date_to, mode, period_type="month"):
        return {
            "date_from": date_from.isoformat() if date_from else False,
            "date_to": date_to.isoformat() if date_to else False,
            "mode": mode,
            "period_type": period_type,
            "string": (
                f"{date_from.strftime('%b %Y')}"
                if date_from and date_to and date_from.day == 1 and date_from.month == date_to.month and date_from.year == date_to.year
                else (
                    f"As of {date_to.strftime('%Y-%m-%d')}"
                    if mode == "single" and date_to
                    else f"{date_from.isoformat() if date_from else '...'} - {date_to.isoformat() if date_to else '...'}"
                )
            ),
        }

    def _default_date_range(self, company):
        today = fields.Date.context_today(self)
        default_filter = self.default_opening_date_filter or "this_month"
        if not self.filter_date_range:
            # Point-in-time reports (Balance Sheet, Trial Balance, Aged AR/AP)
            if default_filter == "last_month":
                d_to = today.replace(day=1) - timedelta(days=1)
            else:
                d_to = today
            return self._get_dates_period(None, d_to, "single", "today")

        if default_filter == "this_year":
            fy = company.compute_fiscalyear_dates(today)
            return self._get_dates_period(fy["date_from"], fy["date_to"], "range", "fiscalyear")
        if default_filter == "this_quarter":
            d_from, d_to = date_utils.get_quarter(today)
            return self._get_dates_period(d_from, d_to, "range", "quarter")
        if default_filter == "last_month":
            last_m_end = today.replace(day=1) - timedelta(days=1)
            last_m_start = last_m_end.replace(day=1)
            return self._get_dates_period(last_m_start, last_m_end, "range", "month")
        if default_filter == "last_quarter":
            q_start, _q_end = date_utils.get_quarter(today)
            prev_end = q_start - timedelta(days=1)
            prev_start, prev_end = date_utils.get_quarter(prev_end)
            return self._get_dates_period(prev_start, prev_end, "range", "quarter")
        if default_filter == "last_year":
            fy = company.compute_fiscalyear_dates(today)
            prev_fy = company.compute_fiscalyear_dates(fy["date_from"] - timedelta(days=1))
            return self._get_dates_period(prev_fy["date_from"], prev_fy["date_to"], "range", "fiscalyear")
        if default_filter == "previous_tax_period":
            d_from, d_to = date_utils.get_quarter(today - relativedelta(months=3))
            return self._get_dates_period(d_from, d_to, "range", "quarter")
        if default_filter == "today":
            return self._get_dates_period(today.replace(day=1), today, "range", "today")

        # Default: this_month
        d_from = today.replace(day=1)
        d_to = (d_from + relativedelta(months=1)) - timedelta(days=1)
        return self._get_dates_period(d_from, d_to, "range", "month")

    def _compute_comparison_periods(self, date_opts, comp_filter, num_periods):
        if comp_filter in (False, "no_comparison") or not num_periods:
            return []
        d_from = fields.Date.to_date(date_opts["date_from"]) if date_opts.get("date_from") else None
        d_to = fields.Date.to_date(date_opts["date_to"]) if date_opts.get("date_to") else fields.Date.context_today(self)
        mode = date_opts.get("mode", "range")
        periods = []
        for idx in range(1, int(num_periods) + 1):
            if comp_filter == "same_last_year":
                p_to = d_to - relativedelta(years=idx)
                p_from = d_from - relativedelta(years=idx) if d_from else None
            else:
                # previous_period
                if d_from and d_to:
                    span_days = (d_to - d_from).days + 1
                    if d_from.day == 1 and d_to == (d_from + relativedelta(months=1)) - timedelta(days=1):
                        p_from = d_from - relativedelta(months=idx)
                        p_to = (p_from + relativedelta(months=1)) - timedelta(days=1)
                    else:
                        p_to = d_from - timedelta(days=1 + (idx - 1) * span_days)
                        p_from = p_to - timedelta(days=span_days - 1)
                else:
                    p_to = d_to - relativedelta(months=idx)
                    p_from = None
            periods.append(self._get_dates_period(p_from, p_to, mode))
        return periods

    def _get_available_variants(self):
        self.ensure_one()
        root = self.root_report_id or self
        candidates = (root | root.variant_report_ids).filtered("active")
        company = self.env.company
        country = company.account_fiscal_country_id or company.country_id
        visible = self.env["account.report"]
        for rep in candidates:
            if rep.availability_condition == "country" and rep.country_id and rep.country_id != country:
                continue
            if rep.availability_condition == "coa" and rep.chart_template and rep.chart_template != company.chart_template:
                continue
            visible |= rep
        return visible.sorted(key=lambda r: (r.id != root.id, r.sequence, r.id))

    def get_options(self, previous_options=None):
        self.ensure_one()
        previous_options = dict(previous_options or {})
        company = self.env.company

        # Resolve variant switch if requested
        variants = self._get_available_variants()
        selected_variant_id = previous_options.get("selected_variant_id") or self.id
        if selected_variant_id not in variants.ids and variants:
            selected_variant_id = variants[0].id
        active_report = self.browse(selected_variant_id) if selected_variant_id else self

        date_opts = dict(previous_options.get("date") or {})
        if not date_opts or previous_options.get("reset_dates"):
            preset = date_opts.get("filter") or active_report.default_opening_date_filter or "this_month"
            date_opts = active_report._resolve_date_preset(preset, company, date_opts)
        elif date_opts.get("filter") and date_opts.get("filter") != "custom" and previous_options.get("apply_preset"):
            date_opts = active_report._resolve_date_preset(date_opts["filter"], company, date_opts)
        else:
            d_from = fields.Date.to_date(date_opts["date_from"]) if date_opts.get("date_from") else None
            d_to = fields.Date.to_date(date_opts["date_to"]) if date_opts.get("date_to") else fields.Date.context_today(self)
            mode = "range" if active_report.filter_date_range else "single"
            period = active_report._get_dates_period(d_from, d_to, mode)
            period["filter"] = date_opts.get("filter") or "custom"
            date_opts = period

        comp_opts = dict(previous_options.get("comparison") or {})
        comp_filter = comp_opts.get("filter", "no_comparison")
        comp_num = int(comp_opts.get("number_period", 1 if comp_filter != "no_comparison" else 0))
        comp_periods = (
            active_report._compute_comparison_periods(date_opts, comp_filter, comp_num)
            if active_report.filter_period_comparison
            else []
        )

        selected_company_ids = previous_options.get("company_ids") or [company.id]
        journals = self.env["account.journal"].search(
            [("company_id", "in", selected_company_ids)],
            order="sequence asc, name asc",
        )
        selected_journal_ids = [
            int(j) for j in (previous_options.get("selected_journal_ids") or [])
        ]
        selected_partner_ids = [
            int(p) for p in (previous_options.get("selected_partner_ids") or [])
        ]
        selected_analytic_ids = [
            int(a) for a in (previous_options.get("analytic_account_ids") or [])
        ]
        analytic_accounts = []
        if active_report.filter_analytic and "account.analytic.account" in self.env:
            analytic_accounts = [
                {"id": a.id, "name": a.display_name}
                for a in self.env["account.analytic.account"].search(
                    [("company_id", "in", selected_company_ids + [False])],
                    order="name asc",
                )
            ]

        available_budgets = []
        selected_budget_ids = [
            int(b) for b in (previous_options.get("selected_budget_ids") or [])
        ]
        if active_report.filter_budgets and "account.report.budget" in self.env:
            available_budgets = [
                {"id": b.id, "name": b.name}
                for b in self.env["account.report.budget"].search(
                    [("company_id", "in", selected_company_ids), ("active", "=", True)],
                    order="sequence asc, name asc",
                )
            ]

        column_groups = [
            {
                "key": "period_0",
                "label": date_opts["string"],
                "date_from": date_opts.get("date_from"),
                "date_to": date_opts.get("date_to"),
                "is_comparison": False,
            }
        ]
        for idx, cp in enumerate(comp_periods, start=1):
            column_groups.append(
                {
                    "key": f"period_{idx}",
                    "label": cp["string"],
                    "date_from": cp.get("date_from"),
                    "date_to": cp.get("date_to"),
                    "is_comparison": True,
                }
            )
        budget_by_id = {b["id"]: b for b in available_budgets}
        for bid in selected_budget_ids:
            bmeta = budget_by_id.get(bid)
            if not bmeta:
                b_rec = self.env["account.report.budget"].browse(bid).exists()
                if b_rec:
                    bmeta = {"id": b_rec.id, "name": b_rec.name}
            if bmeta:
                column_groups.append(
                    {
                        "key": f"budget_{bmeta['id']}",
                        "label": bmeta["name"],
                        "date_from": date_opts.get("date_from"),
                        "date_to": date_opts.get("date_to"),
                        "is_comparison": False,
                        "is_budget": True,
                        "budget_id": bmeta["id"],
                    }
                )

        hide_0_lines = previous_options.get("hide_0_lines")
        if hide_0_lines is None:
            hide_0_lines = active_report.filter_hide_0_lines == "by_default"

        show_growth = (
            active_report.filter_growth_comparison
            and len(comp_periods) == 1
            and not selected_budget_ids
            and len(active_report.column_ids) == 1
        )

        columns = []
        for grp in column_groups:
            for col in active_report.column_ids:
                columns.append(
                    {
                        "column_group_key": grp["key"],
                        "column_group_label": grp["label"],
                        "expression_label": col.expression_label,
                        "name": col.name,
                        "figure_type": col.figure_type,
                        "blank_if_zero": col.blank_if_zero,
                        "sortable": col.sortable,
                        "is_growth": False,
                    }
                )
        if show_growth:
            columns.append(
                {
                    "column_group_key": "growth_0_1",
                    "column_group_label": "%",
                    "expression_label": "__growth__",
                    "name": "%",
                    "figure_type": "percentage",
                    "blank_if_zero": False,
                    "sortable": False,
                    "is_growth": True,
                }
            )

        return {
            "report_id": active_report.id,
            "root_report_id": (active_report.root_report_id or active_report).id,
            "selected_variant_id": active_report.id,
            "available_variants": [
                {"id": v.id, "name": v.name} for v in variants
            ],
            "date": date_opts,
            "comparison": {
                "filter": comp_filter,
                "number_period": comp_num,
                "periods": comp_periods,
            },
            "column_groups": column_groups,
            "columns": columns,
            "show_growth": show_growth,
            "all_entries": bool(previous_options.get("all_entries", False)),
            "unreconciled": bool(previous_options.get("unreconciled", False)),
            "unfold_all": bool(previous_options.get("unfold_all", False)),
            "unfolded_lines": list(previous_options.get("unfolded_lines") or []),
            "hide_0_lines": bool(hide_0_lines),
            "account_type": previous_options.get(
                "account_type",
                active_report.filter_account_type
                if active_report.filter_account_type in ("payable", "receivable")
                else "both",
            ),
            "company_ids": selected_company_ids,
            "journals": [
                {"id": j.id, "name": j.name, "code": j.code, "type": j.type}
                for j in journals
            ],
            "selected_journal_ids": selected_journal_ids,
            "selected_partner_ids": selected_partner_ids,
            "selected_account_ids": [int(a) for a in (previous_options.get("selected_account_ids") or [])],
            "analytic_accounts": analytic_accounts,
            "analytic_account_ids": selected_analytic_ids,
            "available_budgets": available_budgets,
            "selected_budget_ids": selected_budget_ids,
            "search": (previous_options.get("search") or "").strip(),
            "filters_config": {
                "date_range": active_report.filter_date_range,
                "show_draft": active_report.filter_show_draft,
                "unreconciled": active_report.filter_unreconciled,
                "unfold_all": active_report.filter_unfold_all != "never",
                "hide_0_lines": active_report.filter_hide_0_lines != "never",
                "period_comparison": active_report.filter_period_comparison,
                "journals": active_report.filter_journals,
                "analytic": active_report.filter_analytic,
                "partner": active_report.filter_partner,
                "account_type": active_report.filter_account_type != "disabled",
                "budgets": bool(active_report.filter_budgets),
                "search_bar": active_report.search_bar,
            },
        }

    def _resolve_date_preset(self, preset, company, existing=None):
        today = fields.Date.context_today(self)
        existing = existing or {}
        if preset == "custom":
            d_from = fields.Date.to_date(existing.get("date_from")) if existing.get("date_from") else today.replace(day=1)
            d_to = fields.Date.to_date(existing.get("date_to")) if existing.get("date_to") else today
            mode = "range" if self.filter_date_range else "single"
            res = self._get_dates_period(d_from if mode == "range" else None, d_to, mode, "custom")
            res["filter"] = "custom"
            return res

        saved = self.default_opening_date_filter
        self_tmp = self.with_context(ansis_preset_override=preset)
        # Reuse _default_date_range logic for preset
        if preset == "this_year":
            fy = company.compute_fiscalyear_dates(today)
            res = self._get_dates_period(fy["date_from"] if self.filter_date_range else None, fy["date_to"], "range" if self.filter_date_range else "single", "fiscalyear")
        elif preset == "this_quarter":
            d_from, d_to = date_utils.get_quarter(today)
            res = self._get_dates_period(d_from if self.filter_date_range else None, d_to, "range" if self.filter_date_range else "single", "quarter")
        elif preset == "last_month":
            d_to = today.replace(day=1) - timedelta(days=1)
            d_from = d_to.replace(day=1)
            res = self._get_dates_period(d_from if self.filter_date_range else None, d_to, "range" if self.filter_date_range else "single", "month")
        elif preset == "last_quarter":
            q_start, _q_end = date_utils.get_quarter(today)
            prev_end = q_start - timedelta(days=1)
            d_from, d_to = date_utils.get_quarter(prev_end)
            res = self._get_dates_period(d_from if self.filter_date_range else None, d_to, "range" if self.filter_date_range else "single", "quarter")
        elif preset == "last_year":
            fy = company.compute_fiscalyear_dates(today)
            prev_fy = company.compute_fiscalyear_dates(fy["date_from"] - timedelta(days=1))
            res = self._get_dates_period(prev_fy["date_from"] if self.filter_date_range else None, prev_fy["date_to"], "range" if self.filter_date_range else "single", "fiscalyear")
        elif preset == "today":
            d_from = today.replace(day=1)
            res = self._get_dates_period(d_from if self.filter_date_range else None, today, "range" if self.filter_date_range else "single", "today")
        else:
            d_from = today.replace(day=1)
            d_to = (d_from + relativedelta(months=1)) - timedelta(days=1)
            res = self._get_dates_period(d_from if self.filter_date_range else None, d_to, "range" if self.filter_date_range else "single", "month")
        res["filter"] = preset
        return res

    # -------------------------------------------------------------------------
    # DOMAIN & EXPRESSION ENGINES
    # -------------------------------------------------------------------------

    def _get_scope_dates(self, period, date_scope):
        d_from = fields.Date.to_date(period.get("date_from")) if period.get("date_from") else None
        d_to = fields.Date.to_date(period.get("date_to")) if period.get("date_to") else fields.Date.context_today(self)
        company = self.env["res.company"].browse(self.env.company.id)

        if date_scope == "from_beginning":
            return None, d_to
        if date_scope == "from_fiscalyear":
            fy = company.compute_fiscalyear_dates(d_to)
            return fy["date_from"], d_to
        if date_scope == "to_beginning_of_fiscalyear":
            fy = company.compute_fiscalyear_dates(d_to)
            return None, fy["date_from"] - timedelta(days=1)
        if date_scope == "to_beginning_of_period":
            if d_from:
                return None, d_from - timedelta(days=1)
            return None, d_to
        if date_scope == "previous_tax_period":
            if d_from and d_to:
                span = (d_to - d_from).days + 1
                p_to = d_from - timedelta(days=1)
                p_from = p_to - timedelta(days=span - 1)
                return p_from, p_to
            return None, d_to
        # strict_range
        return d_from, d_to

    def _get_period_domain(self, options, period, date_scope="strict_range"):
        d_from, d_to = self._get_scope_dates(period, date_scope)
        domain = [
            ("company_id", "in", options["company_ids"]),
            ("display_type", "not in", ("line_section", "line_note")),
        ]
        if options.get("all_entries"):
            domain.append(("parent_state", "in", ("posted", "draft")))
        else:
            domain.append(("parent_state", "=", "posted"))

        if d_from:
            domain.append(("date", ">=", d_from))
        if d_to:
            domain.append(("date", "<=", d_to))

        if options.get("selected_journal_ids"):
            domain.append(("journal_id", "in", options["selected_journal_ids"]))
        if options.get("selected_partner_ids"):
            domain.append(("partner_id", "in", options["selected_partner_ids"]))
        if options.get("unreconciled"):
            domain.append(("reconciled", "=", False))
        if self.only_tax_exigible:
            domain = expression.AND([domain, self.env["account.move.line"]._get_tax_exigible_domain()])
        if options.get("analytic_account_ids"):
            domain.append(
                (
                    "analytic_distribution",
                    "in",
                    [int(aid) for aid in options["analytic_account_ids"]],
                )
            )

        return domain

    def _get_company_conversion_rate(self, src_company, target_company, period, date_scope):
        """Return currency factor from src_company currency to target_company currency.

        Uses closing rate for balance-sheet / cumulative scopes, and 3-point period
        average rate for strict_range P&L scopes.
        """
        if not src_company or not target_company or src_company.currency_id == target_company.currency_id:
            return 1.0
        d_from, d_to = self._get_scope_dates(period, date_scope)
        d_to = d_to or fields.Date.context_today(self)
        src_curr = src_company.currency_id
        tgt_curr = target_company.currency_id
        if date_scope in ("from_beginning", "to_beginning_of_fiscalyear", "to_beginning_of_period") or not d_from:
            return float(src_curr._convert(1.0, tgt_curr, target_company, d_to, round=False))
        d_mid = d_from + timedelta(days=(d_to - d_from).days // 2)
        rates = [
            float(src_curr._convert(1.0, tgt_curr, target_company, dt, round=False))
            for dt in (d_from, d_mid, d_to)
        ]
        return sum(rates) / len(rates)

    def _sum_aml_balance_consolidated(self, full_domain, options, period, date_scope):
        Aml = self.env["account.move.line"]
        comp_ids = options.get("company_ids") or [self.env.company.id]
        if len(comp_ids) <= 1:
            agg = Aml._read_group(domain=full_domain, aggregates=["balance:sum"])
            return float(agg[0][0] or 0.0) if agg else 0.0

        companies = self.env["res.company"].browse(comp_ids)
        currencies = {c.currency_id.id for c in companies}
        if len(currencies) <= 1:
            agg = Aml._read_group(domain=full_domain, aggregates=["balance:sum"])
            return float(agg[0][0] or 0.0) if agg else 0.0

        target_company = companies[0]
        rows = Aml._read_group(
            domain=full_domain,
            groupby=["company_id"],
            aggregates=["balance:sum"],
        )
        total = 0.0
        for comp, bal in rows:
            rate = self._get_company_conversion_rate(comp, target_company, period, date_scope)
            total += float(bal or 0.0) * rate
        return target_company.currency_id.round(total)

    def _extract_account_ids_from_domain(self, expr_domain, company_ids):
        Account = self.env["account.account"]
        acc_terms = []
        for leaf in expr_domain:
            if isinstance(leaf, (list, tuple)) and len(leaf) == 3:
                fld, op, val = leaf
                if fld.startswith("account_id."):
                    acc_terms.append((fld[len("account_id."):], op, val))
                elif fld == "account_id":
                    acc_terms.append(("id", op, val))
        if not acc_terms:
            return []
        dom = expression.AND([[("company_ids", "in", company_ids)], acc_terms])
        return Account.search(dom).ids

    def _eval_budget_for_accounts(self, budget_id, account_ids, period, date_scope, grouped=False):
        if not account_ids:
            return {} if grouped else 0.0
        d_from, d_to = self._get_scope_dates(period, date_scope)
        dom = [
            ("budget_id", "=", budget_id),
            ("account_id", "in", account_ids),
        ]
        if d_from:
            dom.append(("date", ">=", d_from))
        if d_to:
            dom.append(("date", "<=", d_to))

        BudgetItem = self.env["account.report.budget.item"]
        if grouped:
            rows = BudgetItem._read_group(
                domain=dom,
                groupby=["account_id"],
                aggregates=["amount:sum"],
            )
            return {acc: float(amt or 0.0) for acc, amt in rows if acc}
        agg = BudgetItem._read_group(domain=dom, aggregates=["amount:sum"])
        return float(agg[0][0] or 0.0) if agg else 0.0

    def _eval_domain_expression(self, expr, options, period):
        base_domain = self._get_period_domain(options, period, expr.date_scope)
        try:
            expr_domain = ast.literal_eval(expr.formula or "[]")
        except (ValueError, SyntaxError) as err:
            raise UserError(
                _("Invalid domain formula '%(f)s' on expression '%(l)s': %(err)s",
                  f=expr.formula, l=expr.display_name, err=err)
            ) from err
        full_domain = expression.AND([base_domain, expr_domain])
        sub = (expr.subformula or "sum").strip()
        Aml = self.env["account.move.line"]

        if period.get("is_budget") and sub != "count_rows":
            acct_ids = self._extract_account_ids_from_domain(expr_domain, options["company_ids"])
            val = self._eval_budget_for_accounts(
                period["budget_id"], acct_ids, period, expr.date_scope, grouped=False
            )
            return val, full_domain

        if sub == "count_rows":
            return float(Aml.search_count(full_domain)), full_domain

        total = self._sum_aml_balance_consolidated(full_domain, options, period, expr.date_scope)
        if sub == "-sum":
            total = -total
        elif sub == "sum_if_pos":
            total = total if total > 0 else 0.0
        elif sub == "sum_if_neg":
            total = -total if total < 0 else 0.0
        return total, full_domain

    def _eval_tax_tags_expression(self, expr, options, period):
        tag_root = (expr.formula or "").strip()
        if not tag_root:
            return 0.0, []
        candidate_names = [f"+{tag_root}", f"-{tag_root}", tag_root]
        tags = self.env["account.account.tag"].with_context(active_test=False).search(
            [
                ("applicability", "=", "taxes"),
                ("name", "in", candidate_names),
            ]
        )
        base_domain = self._get_period_domain(options, period, expr.date_scope)
        if not tags:
            return 0.0, expression.AND([base_domain, [("id", "=", False)]])

        self.env["account.move.line"].flush_model(["balance", "tax_tag_invert", "date", "company_id", "parent_state"])
        self.env["account.account.tag"].flush_model(["tax_negate"])

        audit_domain = expression.AND([base_domain, [("tax_tag_ids", "in", tags.ids)]])
        query = self.env["account.move.line"]._where_calc(base_domain)
        sql = SQL(
            """
            SELECT COALESCE(SUM(
                (CASE WHEN tag.tax_negate THEN -1 ELSE 1 END)
                * (CASE WHEN account_move_line.tax_tag_invert THEN -1 ELSE 1 END)
                * account_move_line.balance
            ), 0.0)
            FROM %s
            JOIN account_account_tag_account_move_line_rel rel
              ON rel.account_move_line_id = account_move_line.id
            JOIN account_account_tag tag
              ON tag.id = rel.account_account_tag_id
            WHERE %s
              AND tag.id IN %s
            """,
            query.from_clause,
            query.where_clause or SQL("TRUE"),
            tuple(tags.ids),
        )
        rows = self.env.execute_query(sql)
        val = float(rows[0][0] or 0.0) if rows else 0.0
        if (expr.subformula or "").strip() == "-sum":
            val = -val
        return val, audit_domain

    def _resolve_account_codes_domain(self, formula, company_ids):
        """Parse account_codes formula like '10, 12\\120, -20' into account_id domain."""
        tokens = [t.strip() for t in re.split(r"[\s,;]+", formula or "") if t.strip()]
        if not tokens:
            return [("id", "=", False)]

        Account = self.env["account.account"]
        included_ids = set()
        excluded_ids = set()

        for tok in tokens:
            negated = tok.startswith("-")
            body = tok[1:] if negated else tok
            if "\\" in body:
                inc_part, exc_part = body.split("\\", 1)
                exc_prefixes = [p.strip() for p in exc_part.split("\\") if p.strip()]
            else:
                inc_part = body
                exc_prefixes = []

            dom = [
                ("company_ids", "in", company_ids),
                ("code", "=like", f"{inc_part}%"),
            ]
            for ep in exc_prefixes:
                dom.append(("code", "not like", f"{ep}%"))
            accs = Account.search(dom)
            if negated:
                excluded_ids.update(accs.ids)
            else:
                included_ids.update(accs.ids)

        final_ids = list(included_ids - excluded_ids)
        if not final_ids:
            return [("id", "=", False)]
        return [("account_id", "in", final_ids)]

    def _eval_account_codes_expression(self, expr, options, period):
        base_domain = self._get_period_domain(options, period, expr.date_scope)
        acc_domain = self._resolve_account_codes_domain(expr.formula, options["company_ids"])
        full_domain = expression.AND([base_domain, acc_domain])
        if period.get("is_budget"):
            acct_ids = acc_domain[0][2] if acc_domain and acc_domain[0][0] == "account_id" else []
            val = self._eval_budget_for_accounts(
                period["budget_id"], acct_ids, period, expr.date_scope, grouped=False
            )
            return val, full_domain

        total = self._sum_aml_balance_consolidated(full_domain, options, period, expr.date_scope)
        sub = (expr.subformula or "").strip()
        if sub == "-sum":
            total = -total
        return total, full_domain

    def _eval_external_expression(self, expr, options, period):
        d_from, d_to = self._get_scope_dates(period, expr.date_scope)
        domain = [
            ("target_report_expression_id", "=", expr.id),
            ("company_id", "in", options["company_ids"]),
        ]
        if d_from:
            domain.append(("date", ">=", d_from))
        if d_to:
            domain.append(("date", "<=", d_to))

        Ext = self.env["account.report.external.value"]
        sub = (expr.subformula or "sum").strip()
        if sub == "most_recent":
            rec = Ext.search(domain, order="date desc, id desc", limit=1)
            return float(rec.value if rec else 0.0), []
        recs = Ext.search(domain)
        return float(sum(recs.mapped("value"))), []

    def _eval_custom_expression(self, expr, options, period):
        if not self.custom_handler_model_name or self.custom_handler_model_name not in self.env:
            return 0.0, []
        handler = self.env[self.custom_handler_model_name]
        fn = getattr(handler, expr.formula, None)
        if not fn:
            raise UserError(
                _("Custom report handler '%(m)s' has no method '%(fn)s'.",
                  m=self.custom_handler_model_name, fn=expr.formula)
            )
        res = fn(options, period, expr)
        if isinstance(res, tuple):
            return float(res[0] or 0.0), res[1]
        return float(res or 0.0), []

    @api.model
    def _eval_safe_ast(self, node, vars_map):
        if isinstance(node, ast.Expression):
            return self._eval_safe_ast(node.body, vars_map)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in SAFE_BINOPS:
            left = self._eval_safe_ast(node.left, vars_map)
            right = self._eval_safe_ast(node.right, vars_map)
            return float(SAFE_BINOPS[type(node.op)](left, right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in SAFE_UNARYOPS:
            return float(SAFE_UNARYOPS[type(node.op)](self._eval_safe_ast(node.operand, vars_map)))
        if isinstance(node, ast.Name):
            return float(vars_map.get(node.id, 0.0))
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            key = f"{node.value.id}.{node.attr}"
            return float(vars_map.get(key, 0.0))
        raise UserError(_("Unsupported token in aggregation formula."))

    def _eval_aggregation_expression(self, expr, vars_map, children_sum):
        formula = (expr.formula or "0").strip()
        if formula == "sum_children":
            val = float(children_sum)
        else:
            local_vars = dict(vars_map)
            local_vars["sum_children"] = float(children_sum)
            # Replace dots inside identifiers? No, AST parses CODE.label as Attribute(Name(CODE), label)!
            # Only guard against hyphenated codes if any exist.
            tree = ast.parse(formula, mode="eval")
            val = self._eval_safe_ast(tree, local_vars)

        sub = (expr.subformula or "").strip()
        if sub.startswith("if_above(") and sub.endswith(")"):
            inner = sub[len("if_above("):-1]
            parts = [p.strip() for p in inner.split(",")]
            if len(parts) == 2:
                bound = float(parts[1])
                val = val if val > bound else 0.0
        elif sub.startswith("if_below(") and sub.endswith(")"):
            inner = sub[len("if_below("):-1]
            parts = [p.strip() for p in inner.split(",")]
            if len(parts) == 2:
                bound = float(parts[1])
                val = val if val < bound else 0.0
        elif sub == "if_other_expr_above" or sub == "-sum":
            if sub == "-sum":
                val = -val
        return val

    # -------------------------------------------------------------------------
    # REPORT LINE GENERATION
    # -------------------------------------------------------------------------

    def _format_figure(self, value, figure_type="monetary", blank_if_zero=False):
        if value is None:
            return ""
        company = self.env.company
        curr = company.currency_id
        if blank_if_zero and abs(float(value)) < 1e-6:
            return ""
        if figure_type == "percentage":
            return f"{float(value):.1f}%"
        if figure_type in ("integer", "float"):
            return f"{float(value):,.0f}" if figure_type == "integer" else f"{float(value):,.2f}"
        if figure_type in ("string", "date"):
            return str(value)
        rounded = curr.round(float(value))
        if self.integer_rounding == "HALF-UP":
            rounded = round(rounded)
        elif self.integer_rounding == "UP":
            import math
            rounded = math.ceil(rounded)
        elif self.integer_rounding == "DOWN":
            import math
            rounded = math.floor(rounded)
        formatted = f"{abs(rounded):,.{curr.decimal_places}f}"
        if curr.position == "after":
            txt = f"{formatted} {curr.symbol}"
        else:
            txt = f"{curr.symbol} {formatted}"
        return f"-{txt}" if rounded < 0 else txt

    def _build_groupby_sublines(self, report_line, line_key, options, col_groups):
        """Expand account.report.line.groupby sub-lines when unfolded."""
        groupby_field = (report_line.groupby or "").split(",")[0].strip()
        if groupby_field not in ("account_id", "partner_id", "journal_id"):
            return []

        # Merge audit domains of non-aggregation expressions on this line across period 0
        leaf_exprs = report_line.expression_ids.filtered(
            lambda e: e.engine in ("domain", "tax_tags", "account_codes")
        )
        if not leaf_exprs:
            return []

        Aml = self.env["account.move.line"]
        group_totals = {}  # record_id -> {col_group_key -> {expr_label: val}}
        group_records = {}

        for grp in col_groups:
            for expr in leaf_exprs:
                base_dom = self._get_period_domain(options, grp, expr.date_scope)
                if grp.get("is_budget") and groupby_field == "account_id":
                    if expr.engine == "domain":
                        extra = ast.literal_eval(expr.formula or "[]")
                        acct_ids = self._extract_account_ids_from_domain(extra, options["company_ids"])
                    elif expr.engine == "account_codes":
                        extra = self._resolve_account_codes_domain(expr.formula, options["company_ids"])
                        acct_ids = extra[0][2] if extra and extra[0][0] == "account_id" else []
                    else:
                        acct_ids = []
                    b_map = self._eval_budget_for_accounts(
                        grp["budget_id"], acct_ids, grp, expr.date_scope, grouped=True
                    )
                    for rec, val in b_map.items():
                        group_records[rec.id] = rec
                        group_totals.setdefault(rec.id, {}).setdefault(grp["key"], {})[expr.label] = val
                    continue

                if expr.engine == "domain":
                    extra = ast.literal_eval(expr.formula or "[]")
                    dom = expression.AND([base_dom, extra])
                elif expr.engine == "account_codes":
                    extra = self._resolve_account_codes_domain(expr.formula, options["company_ids"])
                    dom = expression.AND([base_dom, extra])
                else:
                    tag_root = (expr.formula or "").strip()
                    tags = self.env["account.account.tag"].with_context(active_test=False).search(
                        [("applicability", "=", "taxes"), ("name", "in", [f"+{tag_root}", f"-{tag_root}", tag_root])]
                    )
                    dom = expression.AND([base_dom, [("tax_tag_ids", "in", tags.ids)]])

                comp_ids = options.get("company_ids") or [self.env.company.id]
                companies = self.env["res.company"].browse(comp_ids)
                multi_curr = len({c.currency_id.id for c in companies}) > 1
                if multi_curr:
                    rows = Aml._read_group(
                        domain=dom,
                        groupby=[groupby_field, "company_id"],
                        aggregates=["balance:sum"],
                    )
                    target_company = companies[0]
                    for rec, comp, bal in rows:
                        if not rec:
                            continue
                        rate = self._get_company_conversion_rate(comp, target_company, grp, expr.date_scope)
                        val = float(bal or 0.0) * rate
                        if (expr.subformula or "").strip() == "-sum":
                            val = -val
                        group_records[rec.id] = rec
                        cur_map = group_totals.setdefault(rec.id, {}).setdefault(grp["key"], {})
                        cur_map[expr.label] = target_company.currency_id.round(cur_map.get(expr.label, 0.0) + val)
                else:
                    rows = Aml._read_group(
                        domain=dom,
                        groupby=[groupby_field],
                        aggregates=["balance:sum"],
                    )
                    for rec, bal in rows:
                        if not rec:
                            continue
                        val = float(bal or 0.0)
                        if (expr.subformula or "").strip() == "-sum":
                            val = -val
                        group_records[rec.id] = rec
                        group_totals.setdefault(rec.id, {}).setdefault(grp["key"], {})[expr.label] = val

        sublines = []
        sorted_recs = sorted(group_records.values(), key=lambda r: r.display_name or "")
        for rec in sorted_recs:
            rec_key = f"{line_key}~{groupby_field}:{rec.id}"
            cols_out = []
            all_zero = True
            for col in options["columns"]:
                if col.get("is_growth"):
                    v0 = group_totals[rec.id].get("period_0", {}).get(
                        self.column_ids[0].expression_label, 0.0
                    )
                    v1 = group_totals[rec.id].get("period_1", {}).get(
                        self.column_ids[0].expression_label, 0.0
                    )
                    gval = ((v0 - v1) / abs(v1) * 100.0) if v1 else 0.0
                    cols_out.append(
                        {
                            "no_format": gval,
                            "name": self._format_figure(gval, "percentage"),
                            "figure_type": "percentage",
                            "auditable": False,
                            "expression_label": "__growth__",
                            "column_group_key": col["column_group_key"],
                        }
                    )
                    continue

                v = group_totals[rec.id].get(col["column_group_key"], {}).get(
                    col["expression_label"], 0.0
                )
                if abs(v) >= 1e-6:
                    all_zero = False
                cols_out.append(
                    {
                        "no_format": v,
                        "name": self._format_figure(
                            v, col["figure_type"], col["blank_if_zero"]
                        ),
                        "figure_type": col["figure_type"],
                        "auditable": True,
                        "expression_label": col["expression_label"],
                        "column_group_key": col["column_group_key"],
                    }
                )
            if options.get("hide_0_lines") and all_zero:
                continue
            sublines.append(
                {
                    "id": rec_key,
                    "name": rec.display_name,
                    "level": (report_line.hierarchy_level or 0) + 1,
                    "unfoldable": False,
                    "unfolded": False,
                    "parent_id": line_key,
                    "columns": cols_out,
                    "groupby_field": groupby_field,
                    "groupby_res_id": rec.id,
                    "account_id": rec.id if groupby_field == "account_id" else False,
                    "report_line_id": report_line.id,
                }
            )
        return sublines

    def _compute_declarative_lines(self, options):
        self.ensure_one()
        col_groups = options["column_groups"]
        unfolded_set = set(options.get("unfolded_lines") or [])
        unfold_all = bool(options.get("unfold_all"))

        # Evaluate each period column group independently so aggregation codes resolve cleanly
        group_line_values = {grp["key"]: {} for grp in col_groups}  # grp -> line.id -> {label: val}
        group_vars = {grp["key"]: {} for grp in col_groups}         # grp -> "CODE.label" -> val
        audit_domains = {}                                          # (grp_key, line.id, label) -> domain

        def _eval_line_tree(line, grp):
            grp_key = grp["key"]
            children_vals = {}  # label -> sum of direct children
            for child in line.children_ids.sorted("sequence"):
                c_vals = _eval_line_tree(child, grp)
                for lbl, v in c_vals.items():
                    children_vals[lbl] = children_vals.get(lbl, 0.0) + v

            line_vals = {}
            # Evaluate non-aggregation engines first, then aggregation
            non_aggs = line.expression_ids.filtered(lambda e: e.engine != "aggregation")
            aggs = line.expression_ids.filtered(lambda e: e.engine == "aggregation")

            for expr in non_aggs:
                if expr.engine == "domain":
                    val, dom = self._eval_domain_expression(expr, options, grp)
                elif expr.engine == "tax_tags":
                    val, dom = self._eval_tax_tags_expression(expr, options, grp)
                elif expr.engine == "account_codes":
                    val, dom = self._eval_account_codes_expression(expr, options, grp)
                elif expr.engine == "external":
                    val, dom = self._eval_external_expression(expr, options, grp)
                elif expr.engine == "custom":
                    val, dom = self._eval_custom_expression(expr, options, grp)
                else:
                    val, dom = 0.0, []
                line_vals[expr.label] = val
                audit_domains[(grp_key, line.id, expr.label)] = dom
                if line.code:
                    group_vars[grp_key][f"{line.code}.{expr.label}"] = val

            for expr in aggs:
                val = self._eval_aggregation_expression(
                    expr, group_vars[grp_key], children_vals.get(expr.label, 0.0)
                )
                line_vals[expr.label] = val
                if line.code:
                    group_vars[grp_key][f"{line.code}.{expr.label}"] = val

            group_line_values[grp_key][line.id] = line_vals
            return line_vals

        top_lines = self.line_ids.filtered(lambda l: not l.parent_id).sorted("sequence")
        for grp in col_groups:
            for top in top_lines:
                _eval_line_tree(top, grp)

        # Second pass for top-level aggregation formulas that reference sibling lines defined later
        all_lines = self.line_ids.sorted(lambda l: (l.hierarchy_level, l.sequence, l.id))
        for grp in col_groups:
            grp_key = grp["key"]
            for line in reversed(all_lines):
                for expr in line.expression_ids.filtered(lambda e: e.engine == "aggregation"):
                    children_sum = sum(
                        group_line_values[grp_key].get(c.id, {}).get(expr.label, 0.0)
                        for c in line.children_ids
                    )
                    val = self._eval_aggregation_expression(
                        expr, group_vars[grp_key], children_sum
                    )
                    group_line_values[grp_key][line.id][expr.label] = val
                    if line.code:
                        group_vars[grp_key][f"{line.code}.{expr.label}"] = val

        # Flatten hierarchy into viewer rows
        result_lines = []
        search_q = (options.get("search") or "").lower()

        def _append_line(line, parent_key=None):
            line_key = f"line:{line.id}"
            has_children = bool(line.children_ids)
            has_groupby = bool(line.groupby)
            unfoldable = bool(line.foldable and (has_children or has_groupby))
            is_unfolded = not unfoldable or unfold_all or (line_key in unfolded_set)

            cols_out = []
            all_zero = True
            for col in options["columns"]:
                if col.get("is_growth"):
                    base_lbl = self.column_ids[0].expression_label
                    v0 = group_line_values.get("period_0", {}).get(line.id, {}).get(base_lbl, 0.0)
                    v1 = group_line_values.get("period_1", {}).get(line.id, {}).get(base_lbl, 0.0)
                    gval = ((v0 - v1) / abs(v1) * 100.0) if v1 else 0.0
                    cols_out.append(
                        {
                            "no_format": gval,
                            "name": self._format_figure(gval, "percentage"),
                            "figure_type": "percentage",
                            "auditable": False,
                            "expression_label": "__growth__",
                            "column_group_key": col["column_group_key"],
                        }
                    )
                    continue

                grp_key = col["column_group_key"]
                lbl = col["expression_label"]
                val = group_line_values.get(grp_key, {}).get(line.id, {}).get(lbl, 0.0)
                if abs(val) >= 1e-6:
                    all_zero = False
                expr = line.expression_ids.filtered(lambda e, l=lbl: e.label == l)[:1]
                fig_type = expr.figure_type or col["figure_type"]
                blank_zero = expr.blank_if_zero or col["blank_if_zero"]
                auditable = bool(
                    expr and expr.engine in ("domain", "tax_tags", "account_codes") and expr.auditable
                )
                cols_out.append(
                    {
                        "no_format": val,
                        "name": self._format_figure(val, fig_type, blank_zero),
                        "figure_type": fig_type,
                        "auditable": auditable,
                        "expression_label": lbl,
                        "column_group_key": grp_key,
                    }
                )

            if line.hide_if_zero and all_zero:
                return
            if options.get("hide_0_lines") and all_zero and not has_children:
                return
            if search_q and search_q not in (line.name or "").lower() and not has_children:
                return

            result_lines.append(
                {
                    "id": line_key,
                    "name": line.name,
                    "code": line.code or "",
                    "level": line.hierarchy_level or 0,
                    "unfoldable": unfoldable,
                    "unfolded": is_unfolded if unfoldable else False,
                    "parent_id": parent_key,
                    "columns": cols_out,
                    "report_line_id": line.id,
                    "print_on_new_page": line.print_on_new_page,
                }
            )

            if is_unfolded:
                if has_children:
                    for child in line.children_ids.sorted("sequence"):
                        _append_line(child, parent_key=line_key)
                if has_groupby:
                    result_lines.extend(
                        self._build_groupby_sublines(line, line_key, options, col_groups)
                    )

        for top in top_lines:
            _append_line(top)

        return result_lines

    def _get_lines(self, options):
        self.ensure_one()
        if self.custom_handler_model_name and self.custom_handler_model_name in self.env:
            handler = self.env[self.custom_handler_model_name]
            gen = getattr(handler, "_dynamic_lines_generator", None)
            if gen:
                dynamic_lines = gen(self, options)
                if dynamic_lines is not None:
                    return dynamic_lines
        return self._compute_declarative_lines(options)

    # -------------------------------------------------------------------------
    # PUBLIC VIEWER / AUDIT / ANNOTATION / EXPORT API
    # -------------------------------------------------------------------------

    @api.model
    def get_report_information(self, report_id, previous_options=None):
        report = self.browse(report_id).exists()
        if not report:
            raise UserError(_("Accounting report not found."))
        options = report.get_options(previous_options)
        active_report = self.browse(options["selected_variant_id"])
        lines = active_report._get_lines(options)

        annotations = {}
        ann_recs = self.env["ansis.account.report.annotation"].search(
            [
                ("report_id", "=", active_report.id),
                ("company_id", "in", options["company_ids"]),
            ]
        )
        for ann in ann_recs:
            annotations.setdefault(ann.line_key, []).append(
                {
                    "id": ann.id,
                    "date": ann.date.isoformat() if ann.date else "",
                    "text": ann.text,
                    "author": ann.user_id.name or "",
                }
            )

        custom_buttons = []
        if active_report.custom_handler_model_name and active_report.custom_handler_model_name in self.env:
            handler = self.env[active_report.custom_handler_model_name]
            btn_fn = getattr(handler, "_get_custom_buttons", None)
            if btn_fn:
                custom_buttons = btn_fn(active_report, options)

        curr = self.env.company.currency_id
        return {
            "report_id": active_report.id,
            "report_name": active_report.name,
            "custom_handler_model_name": active_report.custom_handler_model_name or "",
            "options": options,
            "columns": options["columns"],
            "lines": lines,
            "annotations": annotations,
            "custom_buttons": custom_buttons,
            "currency_symbol": curr.symbol,
            "decimal_places": curr.decimal_places,
        }

    def open_audit_action(self, options, line_key, column_group_key="period_0", expression_label=None):
        self.ensure_one()
        period = next(
            (g for g in options.get("column_groups", []) if g["key"] == column_group_key),
            options.get("column_groups", [{}])[0],
        )
        domain = None

        if self.custom_handler_model_name and self.custom_handler_model_name in self.env:
            handler = self.env[self.custom_handler_model_name]
            audit_fn = getattr(handler, "_get_audit_domain", None)
            if audit_fn:
                domain = audit_fn(self, options, line_key, period, expression_label)

        if domain is None and line_key.startswith("line:"):
            parts = line_key.split("~")
            line_id = int(parts[0].split(":")[1])
            report_line = self.env["account.report.line"].browse(line_id).exists()
            if report_line:
                expr = (
                    report_line.expression_ids.filtered(lambda e: e.label == expression_label)[:1]
                    or report_line.expression_ids[:1]
                )
                if expr:
                    base_dom = self._get_period_domain(options, period, expr.date_scope)
                    if expr.engine == "domain":
                        domain = expression.AND([base_dom, ast.literal_eval(expr.formula or "[]")])
                    elif expr.engine == "account_codes":
                        domain = expression.AND(
                            [base_dom, self._resolve_account_codes_domain(expr.formula, options["company_ids"])]
                        )
                    elif expr.engine == "tax_tags":
                        tag_root = (expr.formula or "").strip()
                        tags = self.env["account.account.tag"].with_context(active_test=False).search(
                            [("applicability", "=", "taxes"), ("name", "in", [f"+{tag_root}", f"-{tag_root}", tag_root])]
                        )
                        domain = expression.AND([base_dom, [("tax_tag_ids", "in", tags.ids)]])
                    else:
                        domain = base_dom
                if domain is not None and len(parts) > 1 and ":" in parts[1]:
                    gb_field, gb_id = parts[1].split(":", 1)
                    if gb_field in ("account_id", "partner_id", "journal_id") and gb_id.isdigit():
                        domain = expression.AND([domain, [(gb_field, "=", int(gb_id))]])

        if domain is None:
            domain = self._get_period_domain(options, period, "strict_range")

        return {
            "name": _("Audit: %s", self.name),
            "type": "ir.actions.act_window",
            "res_model": "account.move.line",
            "view_mode": "list,form",
            "views": [
                [self.env.ref("account.view_move_line_tree").id, "list"],
                [False, "form"],
            ],
            "domain": domain,
        }

    @api.model
    def open_general_ledger_for_account(self, options, account_id):
        gl_report = self.env.ref("ansis_account_reports.general_ledger_report", raise_if_not_found=False)
        if not gl_report:
            gl_report = self.search(
                [("custom_handler_model_name", "=", "ansis.general.ledger.report.handler")],
                limit=1,
            )
        if not gl_report:
            raise UserError(_("General Ledger report not found."))

        account = self.env["account.account"].browse(int(account_id)).exists()
        if not account:
            raise UserError(_("Account not found."))

        src_opts = options or {}
        src_date = src_opts.get("date") or {}
        d_to = (
            fields.Date.to_date(src_date.get("date_to"))
            if src_date.get("date_to")
            else fields.Date.context_today(self)
        )
        if src_date.get("date_from"):
            d_from = fields.Date.to_date(src_date.get("date_from"))
        else:
            d_from = self.env.company.compute_fiscalyear_dates(d_to)["date_from"]

        gl_options = {
            "date": {
                "filter": "custom",
                "mode": "range",
                "date_from": d_from.isoformat(),
                "date_to": d_to.isoformat(),
            },
            "company_ids": list(src_opts.get("company_ids") or [self.env.company.id]),
            "selected_journal_ids": list(src_opts.get("selected_journal_ids") or []),
            "all_entries": bool(src_opts.get("all_entries", False)),
            "analytic_account_ids": list(src_opts.get("analytic_account_ids") or []),
            "selected_account_ids": [account.id],
            "search": account.display_name,
            "unfolded_lines": [f"gl_acc:{account.id}"],
            "unfold_all": False,
            "hide_0_lines": False,
        }
        return {
            "type": "ir.actions.client",
            "tag": "ansis_account_report",
            "name": _("General Ledger: %s", account.display_name),
            "params": {
                "report_id": gl_report.id,
                "options": gl_options,
            },
        }

    @api.model
    def get_account_ledger_lines(self, report_id, options, account_id, limit=20, offset=0):
        """Return paginated latest journal items for an account scoped to active report options."""
        report = self.browse(int(report_id)).exists()
        if not report:
            raise UserError(_("Accounting report not found."))
        account = self.env["account.account"].browse(int(account_id)).exists()
        if not account:
            raise UserError(_("Account not found."))

        limit = max(1, min(int(limit or 20), 100))
        offset = max(0, int(offset or 0))

        opts = report.get_options(options or {})
        period = opts["column_groups"][0]
        date_scope = "from_beginning" if (opts.get("date") or {}).get("mode") == "single" else "strict_range"
        domain = report._get_period_domain(opts, period, date_scope) + [("account_id", "=", account.id)]

        Aml = self.env["account.move.line"]
        total_count = Aml.search_count(domain)
        amls = Aml.search(domain, order="date desc, id desc", limit=limit, offset=offset)

        return {
            "account_id": account.id,
            "account_name": account.display_name,
            "total_count": total_count,
            "limit": limit,
            "offset": offset,
            "lines": [
                {
                    "id": aml.id,
                    "move_id": aml.move_id.id,
                    "move_name": aml.move_id.name or str(aml.id),
                    "date": aml.date.isoformat() if aml.date else "",
                    "partner_name": aml.partner_id.name or "",
                    "label": aml.name or aml.ref or "",
                    "journal_code": aml.journal_id.code or "",
                    "debit": float(aml.debit or 0.0),
                    "debit_formatted": report._format_figure(aml.debit or 0.0, "monetary", blank_if_zero=True),
                    "credit": float(aml.credit or 0.0),
                    "credit_formatted": report._format_figure(aml.credit or 0.0, "monetary", blank_if_zero=True),
                    "balance": float(aml.balance or 0.0),
                    "balance_formatted": report._format_figure(aml.balance or 0.0, "monetary"),
                }
                for aml in amls
            ],
        }

    @api.model
    def save_annotation(self, report_id, line_key, date_to, text):
        report = self.browse(report_id).exists()
        if not report or not (text or "").strip():
            raise UserError(_("Annotation text is required."))
        ann = self.env["ansis.account.report.annotation"].create(
            {
                "report_id": report.id,
                "company_id": self.env.company.id,
                "line_key": line_key,
                "date": fields.Date.to_date(date_to) if date_to else fields.Date.context_today(self),
                "text": text.strip(),
            }
        )
        return {
            "id": ann.id,
            "date": ann.date.isoformat(),
            "text": ann.text,
            "author": ann.user_id.name or "",
        }

    @api.model
    def delete_annotation(self, annotation_id):
        ann = self.env["ansis.account.report.annotation"].browse(annotation_id).exists()
        if ann:
            ann.unlink()
        return True

    def export_to_xlsx(self, options=None):
        self.ensure_one()
        if xlsxwriter is None:
            raise UserError(_("xlsxwriter is required to export XLSX reports."))
        opts = self.get_options(options)
        active_report = self.browse(opts["selected_variant_id"])
        lines = active_report._get_lines(opts)

        output = io.BytesIO()
        wb = xlsxwriter.Workbook(output, {"in_memory": True})
        ws = wb.add_worksheet(active_report.name[:31] or "Report")

        title_fmt = wb.add_format({"bold": True, "font_size": 14, "font_name": "Arial"})
        sub_fmt = wb.add_format({"italic": True, "font_size": 10, "font_name": "Arial"})
        hdr_fmt = wb.add_format({"bold": True, "bg_color": "#E9ECEF", "border": 1, "font_name": "Arial"})
        num_fmt = wb.add_format({"num_format": "#,##0.00", "font_name": "Arial"})
        num_bold_fmt = wb.add_format({"bold": True, "num_format": "#,##0.00", "font_name": "Arial"})
        txt_fmt = wb.add_format({"font_name": "Arial"})
        txt_bold_fmt = wb.add_format({"bold": True, "font_name": "Arial"})

        ws.write(0, 0, f"{self.env.company.name} — {active_report.name}", title_fmt)
        ws.write(1, 0, f"Period: {opts['date']['string']}", sub_fmt)

        row_idx = 3
        ws.write(row_idx, 0, "Line", hdr_fmt)
        for col_idx, col in enumerate(opts["columns"], start=1):
            hdr_label = col["name"]
            if len(opts["column_groups"]) > 1 and not col.get("is_growth"):
                hdr_label = f"{col['name']} ({col['column_group_label']})"
            ws.write(row_idx, col_idx, hdr_label, hdr_fmt)
            ws.set_column(col_idx, col_idx, 18)
        ws.set_column(0, 0, 48)

        for line in lines:
            row_idx += 1
            indent = "  " * int(line.get("level") or 0)
            is_bold = (line.get("level") or 0) <= 1
            ws.write(row_idx, 0, f"{indent}{line.get('name', '')}", txt_bold_fmt if is_bold else txt_fmt)
            for col_idx, cell in enumerate(line.get("columns", []), start=1):
                val = cell.get("no_format")
                if isinstance(val, (int, float)) and cell.get("figure_type") not in ("string", "date"):
                    ws.write_number(row_idx, col_idx, float(val), num_bold_fmt if is_bold else num_fmt)
                else:
                    ws.write(row_idx, col_idx, cell.get("name", ""), txt_bold_fmt if is_bold else txt_fmt)

        wb.close()
        output.seek(0)
        return output.read()

    def export_to_pdf(self, options=None):
        self.ensure_one()
        opts = self.get_options(options)
        active_report = self.browse(opts["selected_variant_id"])
        lines = active_report._get_lines(opts)
        pdf_action = self.env.ref("ansis_account_reports.action_report_account_report_pdf")
        data = {
            "report_name": active_report.name,
            "company_name": self.env.company.name,
            "period_string": opts["date"]["string"],
            "columns": opts["columns"],
            "lines": lines,
        }
        pdf_bytes, _ext = pdf_action._render_qweb_pdf(
            "ansis_account_reports.action_report_account_report_pdf",
            res_ids=[active_report.id],
            data=data,
        )
        return pdf_bytes

    def action_open_report(self):
        self.ensure_one()
        return {
            "type": "ir.actions.client",
            "name": self.name,
            "tag": "ansis_account_report",
            "params": {"report_id": self.id},
            "context": {"active_id": self.id},
        }

    def apply_tax_carryover(self, options=None, carryover_date=None):
        """Evaluate carryover expressions and store external carryover values for the next period."""
        self.ensure_one()
        opts = self.get_options(options)
        period = opts["column_groups"][0]
        d_to = (
            fields.Date.to_date(period.get("date_to"))
            if period.get("date_to")
            else fields.Date.context_today(self)
        )
        target_date = carryover_date or (d_to + timedelta(days=1))
        company_id = (opts.get("company_ids") or [self.env.company.id])[0]
        company = self.env["res.company"].browse(company_id)

        carry_exprs = self.line_ids.mapped("expression_ids").filtered(
            lambda e: e.carryover_target or (e.label or "").startswith("_carryover_")
        )
        if not carry_exprs:
            return self.env["account.report.external.value"]

        # Evaluate report once to resolve dependent aggregation/code expressions
        self._get_lines(opts)
        Ext = self.env["account.report.external.value"]
        created_or_updated = Ext

        for expr in carry_exprs:
            target_expr = expr._get_carryover_target_expression(opts)
            if not target_expr:
                continue
            val = 0.0
            if expr.engine == "domain":
                val, _dom = self._eval_domain_expression(expr, opts, period)
            elif expr.engine == "tax_tags":
                val, _dom = self._eval_tax_tags_expression(expr, opts, period)
            elif expr.engine == "account_codes":
                val, _dom = self._eval_account_codes_expression(expr, opts, period)
            elif expr.engine == "external":
                val, _dom = self._eval_external_expression(expr, opts, period)
            elif expr.engine == "custom":
                val, _dom = self._eval_custom_expression(expr, opts, period)
            elif expr.engine == "aggregation":
                # Build code map from current line values
                code_vars = {}
                for line in self.line_ids:
                    if line.code:
                        for le in line.expression_ids:
                            if le.engine == "tax_tags":
                                v, _dom = self._eval_tax_tags_expression(le, opts, period)
                            elif le.engine == "domain":
                                v, _dom = self._eval_domain_expression(le, opts, period)
                            elif le.engine == "external":
                                v, _dom = self._eval_external_expression(le, opts, period)
                            elif le.engine == "account_codes":
                                v, _dom = self._eval_account_codes_expression(le, opts, period)
                            else:
                                v = 0.0
                            code_vars[f"{line.code}.{le.label}"] = v
                val = self._eval_aggregation_expression(expr, code_vars, 0.0)

            val = company.currency_id.round(val)
            if company.currency_id.is_zero(val):
                continue

            existing = Ext.search(
                [
                    ("target_report_expression_id", "=", target_expr.id),
                    ("company_id", "=", company_id),
                    ("date", "=", target_date),
                    ("carryover_origin_report_line_id", "=", expr.report_line_id.id),
                    ("carryover_origin_expression_label", "=", expr.label),
                ],
                limit=1,
            )
            vals = {
                "name": _("Carryover from %s (%s)", expr.report_line_id.name, d_to),
                "value": val,
                "date": target_date,
                "target_report_expression_id": target_expr.id,
                "company_id": company_id,
                "carryover_origin_report_line_id": expr.report_line_id.id,
                "carryover_origin_expression_label": expr.label,
            }
            if existing:
                existing.write(vals)
                created_or_updated |= existing
            else:
                created_or_updated |= Ext.create(vals)
        return created_or_updated

    def action_custom_button(self, options, button_key):
        self.ensure_one()
        if self.custom_handler_model_name and self.custom_handler_model_name in self.env:
            handler = self.env[self.custom_handler_model_name]
            fn = getattr(handler, f"_button_{button_key}", None)
            if fn:
                return fn(self, options)
        return False
