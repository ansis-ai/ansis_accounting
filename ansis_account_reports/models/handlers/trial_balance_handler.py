# -*- coding: utf-8 -*-
from odoo import _, models


class AnsisTrialBalanceReportHandler(models.AbstractModel):
    _name = "ansis.trial.balance.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Trial Balance Report Handler"

    def _dynamic_lines_generator(self, report, options):
        Aml = self.env["account.move.line"]
        period = options["column_groups"][0]
        search_q = (options.get("search") or "").lower()

        init_dom = report._get_period_domain(options, period, "to_beginning_of_period")
        period_dom = report._get_period_domain(options, period, "strict_range")

        # Initial balance before period start
        init_map = {}
        if period.get("date_from"):
            for acc, bal in Aml._read_group(
                domain=init_dom, groupby=["account_id"], aggregates=["balance:sum"]
            ):
                if acc:
                    init_map[acc.id] = float(bal or 0.0)

        period_map = {}
        for acc, deb, cred in Aml._read_group(
            domain=period_dom,
            groupby=["account_id"],
            aggregates=["debit:sum", "credit:sum"],
        ):
            if acc:
                period_map[acc.id] = (float(deb or 0.0), float(cred or 0.0))

        acc_ids = sorted(set(init_map.keys()) | set(period_map.keys()))
        accounts = self.env["account.account"].browse(acc_ids).sorted(
            key=lambda a: (a.code or "", a.name or "")
        )

        lines = []
        totals = {
            "initial_debit": 0.0,
            "initial_credit": 0.0,
            "period_debit": 0.0,
            "period_credit": 0.0,
            "end_debit": 0.0,
            "end_credit": 0.0,
        }

        for acc in accounts:
            if search_q and search_q not in (acc.display_name or "").lower():
                continue
            init_bal = init_map.get(acc.id, 0.0)
            p_deb, p_cred = period_map.get(acc.id, (0.0, 0.0))
            end_bal = init_bal + p_deb - p_cred

            row_vals = {
                "initial_debit": init_bal if init_bal > 0 else 0.0,
                "initial_credit": -init_bal if init_bal < 0 else 0.0,
                "period_debit": p_deb,
                "period_credit": p_cred,
                "end_debit": end_bal if end_bal > 0 else 0.0,
                "end_credit": -end_bal if end_bal < 0 else 0.0,
            }
            if options.get("hide_0_lines") and all(abs(v) < 1e-6 for v in row_vals.values()):
                continue

            for k, v in row_vals.items():
                totals[k] += v

            cols = [
                self._make_col(
                    report,
                    row_vals.get(c["expression_label"], 0.0),
                    c,
                    auditable=True,
                )
                for c in options["columns"]
            ]
            lines.append(
                self._make_line(
                    f"tb_acc:{acc.id}",
                    acc.display_name,
                    cols,
                    level=2,
                    account_id=acc.id,
                )
            )

        total_cols = [
            self._make_col(report, totals.get(c["expression_label"], 0.0), c, auditable=False)
            for c in options["columns"]
        ]
        lines.append(self._make_line("tb_total", _("Total"), total_cols, level=0))
        return lines

    def _get_audit_domain(self, report, options, line_key, period, expression_label=None):
        scope = "to_beginning_of_period" if (expression_label or "").startswith("initial_") else "strict_range"
        if (expression_label or "").startswith("end_"):
            scope = "from_beginning"
        dom = report._get_period_domain(options, period, scope)
        if line_key.startswith("tb_acc:"):
            acc_id = int(line_key.split(":")[1])
            dom.append(("account_id", "=", acc_id))
        return dom
