# -*- coding: utf-8 -*-
from odoo import _, models


class AnsisGeneralLedgerReportHandler(models.AbstractModel):
    _name = "ansis.general.ledger.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "General Ledger Report Handler"

    def _dynamic_lines_generator(self, report, options):
        Aml = self.env["account.move.line"]
        period = options["column_groups"][0]
        unfolded_set = set(options.get("unfolded_lines") or [])
        unfold_all = bool(options.get("unfold_all"))
        search_q = (options.get("search") or "").lower()

        init_dom = report._get_period_domain(options, period, "to_beginning_of_period")
        period_dom = report._get_period_domain(options, period, "strict_range")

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

        selected_account_ids = {int(a) for a in (options.get("selected_account_ids") or [])}
        if selected_account_ids:
            acc_ids = sorted(selected_account_ids)
        else:
            acc_ids = sorted(set(init_map.keys()) | set(period_map.keys()))
        accounts = self.env["account.account"].browse(acc_ids).exists().sorted(
            key=lambda a: (a.code or "", a.name or "")
        )

        lines = []
        tot_deb = 0.0
        tot_cred = 0.0
        tot_bal = 0.0
        line_limit = 2000 if len(accounts) == 1 else 200

        for acc in accounts:
            if search_q and not selected_account_ids and search_q not in (acc.display_name or "").lower():
                continue
            init_bal = init_map.get(acc.id, 0.0)
            p_deb, p_cred = period_map.get(acc.id, (0.0, 0.0))
            end_bal = init_bal + p_deb - p_cred
            if (
                options.get("hide_0_lines")
                and acc.id not in selected_account_ids
                and abs(init_bal) < 1e-6
                and abs(p_deb) < 1e-6
                and abs(p_cred) < 1e-6
            ):
                continue

            tot_deb += p_deb
            tot_cred += p_cred
            tot_bal += end_bal

            line_key = f"gl_acc:{acc.id}"
            is_unfolded = unfold_all or (line_key in unfolded_set)

            cols = []
            for c in options["columns"]:
                lbl = c["expression_label"]
                if lbl == "date":
                    cols.append(self._make_str_col("", c))
                elif lbl == "communication":
                    cols.append(self._make_str_col("", c))
                elif lbl == "partner_name":
                    cols.append(self._make_str_col("", c))
                elif lbl == "debit":
                    cols.append(self._make_col(report, p_deb, c, auditable=True))
                elif lbl == "credit":
                    cols.append(self._make_col(report, p_cred, c, auditable=True))
                elif lbl == "balance":
                    cols.append(self._make_col(report, end_bal, c, auditable=True))
                else:
                    cols.append(self._make_col(report, 0.0, c))

            lines.append(
                self._make_line(
                    line_key,
                    acc.display_name,
                    cols,
                    level=1,
                    unfoldable=True,
                    unfolded=is_unfolded,
                    account_id=acc.id,
                )
            )

            if is_unfolded:
                if abs(init_bal) >= 1e-6:
                    init_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl in ("date", "communication", "partner_name"):
                            init_cols.append(self._make_str_col("", c))
                        elif lbl == "balance":
                            init_cols.append(self._make_col(report, init_bal, c))
                        else:
                            init_cols.append(self._make_col(report, 0.0, c, blank_if_zero=True))
                    lines.append(
                        self._make_line(
                            f"gl_init:{acc.id}",
                            _("Initial Balance"),
                            init_cols,
                            level=3,
                            parent_id=line_key,
                        )
                    )

                running = init_bal
                acc_dom = period_dom + [("account_id", "=", acc.id)]
                total_aml_count = Aml.search_count(acc_dom)
                amls = Aml.search(
                    acc_dom,
                    order="date asc, move_id asc, id asc",
                    limit=line_limit,
                )
                for aml in amls:
                    running += aml.balance
                    aml_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl == "date":
                            aml_cols.append(self._make_str_col(aml.date.isoformat() if aml.date else "", c))
                        elif lbl == "communication":
                            aml_cols.append(self._make_str_col(aml.name or aml.ref or "", c))
                        elif lbl == "partner_name":
                            aml_cols.append(self._make_str_col(aml.partner_id.name or "", c))
                        elif lbl == "debit":
                            aml_cols.append(self._make_col(report, aml.debit, c, auditable=True))
                        elif lbl == "credit":
                            aml_cols.append(self._make_col(report, aml.credit, c, auditable=True))
                        elif lbl == "balance":
                            aml_cols.append(self._make_col(report, running, c, auditable=True))
                        else:
                            aml_cols.append(self._make_col(report, 0.0, c))
                    lines.append(
                        self._make_line(
                            f"gl_aml:{aml.id}",
                            aml.move_id.name or str(aml.id),
                            aml_cols,
                            level=3,
                            parent_id=line_key,
                        )
                    )

                if total_aml_count > line_limit:
                    more_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl in ("date", "communication", "partner_name"):
                            more_cols.append(self._make_str_col("", c))
                        elif lbl == "balance":
                            more_cols.append(self._make_col(report, end_bal, c, auditable=True))
                        else:
                            more_cols.append(self._make_col(report, 0.0, c, blank_if_zero=True))
                    lines.append(
                        self._make_line(
                            f"gl_more:{acc.id}",
                            _(
                                "... and %s more journal items (click balance to view all)",
                                total_aml_count - line_limit,
                            ),
                            more_cols,
                            level=3,
                            parent_id=line_key,
                        )
                    )

        total_cols = []
        for c in options["columns"]:
            lbl = c["expression_label"]
            if lbl in ("date", "communication", "partner_name"):
                total_cols.append(self._make_str_col("", c))
            elif lbl == "debit":
                total_cols.append(self._make_col(report, tot_deb, c))
            elif lbl == "credit":
                total_cols.append(self._make_col(report, tot_cred, c))
            elif lbl == "balance":
                total_cols.append(self._make_col(report, tot_bal, c))
            else:
                total_cols.append(self._make_col(report, 0.0, c))
        lines.append(self._make_line("gl_total", _("Total General Ledger"), total_cols, level=0))
        return lines

    def _get_audit_domain(self, report, options, line_key, period, expression_label=None):
        dom = report._get_period_domain(options, period, "strict_range")
        if line_key.startswith("gl_acc:") or line_key.startswith("gl_more:"):
            dom.append(("account_id", "=", int(line_key.split(":")[1])))
        elif line_key.startswith("gl_aml:"):
            dom = [("id", "=", int(line_key.split(":")[1]))]
        return dom
