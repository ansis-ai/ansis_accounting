# -*- coding: utf-8 -*-
from odoo import _, models


class AnsisPartnerLedgerReportHandler(models.AbstractModel):
    _name = "ansis.partner.ledger.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Partner Ledger Report Handler"

    def _account_types_from_options(self, options):
        at = options.get("account_type", "both")
        if at == "receivable":
            return ("asset_receivable",)
        if at == "payable":
            return ("liability_payable",)
        return ("asset_receivable", "liability_payable")

    def _dynamic_lines_generator(self, report, options):
        Aml = self.env["account.move.line"]
        period = options["column_groups"][0]
        unfolded_set = set(options.get("unfolded_lines") or [])
        unfold_all = bool(options.get("unfold_all"))
        search_q = (options.get("search") or "").lower()
        account_types = self._account_types_from_options(options)

        base_type_leaf = ("account_id.account_type", "in", account_types)
        init_dom = report._get_period_domain(options, period, "to_beginning_of_period") + [base_type_leaf]
        period_dom = report._get_period_domain(options, period, "strict_range") + [base_type_leaf]

        init_map = {}
        if period.get("date_from"):
            for partner, bal in Aml._read_group(
                domain=init_dom, groupby=["partner_id"], aggregates=["balance:sum"]
            ):
                if partner:
                    init_map[partner.id] = float(bal or 0.0)

        period_map = {}
        for partner, deb, cred in Aml._read_group(
            domain=period_dom,
            groupby=["partner_id"],
            aggregates=["debit:sum", "credit:sum"],
        ):
            if partner:
                period_map[partner.id] = (float(deb or 0.0), float(cred or 0.0))

        partner_ids = sorted(set(init_map.keys()) | set(period_map.keys()))
        partners = self.env["res.partner"].browse(partner_ids).sorted(key=lambda p: p.name or "")

        lines = []
        tot_deb = 0.0
        tot_cred = 0.0
        tot_bal = 0.0

        for partner in partners:
            if search_q and search_q not in (partner.name or "").lower():
                continue
            init_bal = init_map.get(partner.id, 0.0)
            p_deb, p_cred = period_map.get(partner.id, (0.0, 0.0))
            end_bal = init_bal + p_deb - p_cred
            if options.get("hide_0_lines") and abs(end_bal) < 1e-6 and abs(p_deb) < 1e-6 and abs(p_cred) < 1e-6:
                continue

            tot_deb += p_deb
            tot_cred += p_cred
            tot_bal += end_bal

            line_key = f"pl_partner:{partner.id}"
            is_unfolded = unfold_all or (line_key in unfolded_set)

            cols = []
            for c in options["columns"]:
                lbl = c["expression_label"]
                if lbl in ("journal_code", "account_code", "date_maturity", "matching_number"):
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
                    partner.display_name,
                    cols,
                    level=1,
                    unfoldable=True,
                    unfolded=is_unfolded,
                )
            )

            if is_unfolded:
                running = init_bal
                amls = Aml.search(
                    period_dom + [("partner_id", "=", partner.id)],
                    order="date asc, id asc",
                    limit=200,
                )
                for aml in amls:
                    running += aml.balance
                    aml_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl == "journal_code":
                            aml_cols.append(self._make_str_col(aml.journal_id.code or "", c))
                        elif lbl == "account_code":
                            aml_cols.append(self._make_str_col(aml.account_id.code or "", c))
                        elif lbl == "date_maturity":
                            aml_cols.append(self._make_str_col(aml.date_maturity.isoformat() if aml.date_maturity else "", c))
                        elif lbl == "matching_number":
                            aml_cols.append(self._make_str_col(aml.matching_number or "", c))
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
                            f"pl_aml:{aml.id}",
                            f"{aml.date.isoformat() if aml.date else ''} {aml.move_id.name or ''}".strip(),
                            aml_cols,
                            level=3,
                            parent_id=line_key,
                        )
                    )

        total_cols = []
        for c in options["columns"]:
            lbl = c["expression_label"]
            if lbl in ("journal_code", "account_code", "date_maturity", "matching_number"):
                total_cols.append(self._make_str_col("", c))
            elif lbl == "debit":
                total_cols.append(self._make_col(report, tot_deb, c))
            elif lbl == "credit":
                total_cols.append(self._make_col(report, tot_cred, c))
            elif lbl == "balance":
                total_cols.append(self._make_col(report, tot_bal, c))
            else:
                total_cols.append(self._make_col(report, 0.0, c))
        lines.append(self._make_line("pl_total", _("Total Partner Ledger"), total_cols, level=0))
        return lines

    def _get_audit_domain(self, report, options, line_key, period, expression_label=None):
        dom = report._get_period_domain(options, period, "strict_range") + [
            ("account_id.account_type", "in", self._account_types_from_options(options))
        ]
        if line_key.startswith("pl_partner:"):
            dom.append(("partner_id", "=", int(line_key.split(":")[1])))
        elif line_key.startswith("pl_aml:"):
            dom = [("id", "=", int(line_key.split(":")[1]))]
        return dom
