# -*- coding: utf-8 -*-
from odoo import _, models


class AnsisJournalReportHandler(models.AbstractModel):
    """Journal Audit Report grouped by Journal with entry lines & Tax Summary."""

    _name = "ansis.journal.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Journal Audit Report Handler"

    def _dynamic_lines_generator(self, report, options):
        Aml = self.env["account.move.line"]
        period = options["column_groups"][0]
        unfolded_set = set(options.get("unfolded_lines") or [])
        unfold_all = bool(options.get("unfold_all"))
        search_q = (options.get("search") or "").lower()

        dom = report._get_period_domain(options, period, "strict_range")
        amls = Aml.search(dom, order="journal_id asc, date asc, move_id asc, id asc")

        by_journal = {}
        journal_objs = {}
        for aml in amls:
            j = aml.journal_id
            if not j:
                continue
            if search_q and search_q not in (j.name or "").lower() and search_q not in (aml.move_id.name or "").lower() and search_q not in (aml.name or "").lower():
                continue
            journal_objs[j.id] = j
            jdata = by_journal.setdefault(
                j.id,
                {
                    "amls": [],
                    "debit": 0.0,
                    "credit": 0.0,
                    "balance": 0.0,
                    "move_names": [],
                    "taxes": {},
                },
            )
            jdata["amls"].append(aml)
            jdata["debit"] += aml.debit
            jdata["credit"] += aml.credit
            jdata["balance"] += aml.balance
            if aml.move_id.name and (not jdata["move_names"] or jdata["move_names"][-1] != aml.move_id.name):
                jdata["move_names"].append(aml.move_id.name)
            if aml.tax_line_id:
                tentry = jdata["taxes"].setdefault(
                    aml.tax_line_id.id,
                    {"name": aml.tax_line_id.name, "base": 0.0, "tax": 0.0},
                )
                tentry["tax"] += aml.balance
                tentry["base"] += aml.tax_base_amount

        lines = []
        tot_deb = 0.0
        tot_cred = 0.0

        for jid in sorted(by_journal.keys(), key=lambda i: (journal_objs[i].sequence, journal_objs[i].name)):
            j = journal_objs[jid]
            jdata = by_journal[jid]
            tot_deb += jdata["debit"]
            tot_cred += jdata["credit"]
            j_key = f"ja_journal:{jid}"
            is_unfolded = unfold_all or (j_key in unfolded_set)

            cols = []
            for c in options["columns"]:
                lbl = c["expression_label"]
                if lbl == "date":
                    cols.append(self._make_str_col("", c))
                elif lbl == "move_name":
                    cnt = len(jdata["move_names"])
                    cols.append(self._make_str_col(_("%d entries", cnt), c))
                elif lbl in ("account_code", "partner_name", "label"):
                    cols.append(self._make_str_col("", c))
                elif lbl == "debit":
                    cols.append(self._make_col(report, jdata["debit"], c, auditable=True))
                elif lbl == "credit":
                    cols.append(self._make_col(report, jdata["credit"], c, auditable=True))
                elif lbl == "balance":
                    cols.append(self._make_col(report, jdata["balance"], c, auditable=True))
                else:
                    cols.append(self._make_col(report, 0.0, c))

            lines.append(
                self._make_line(
                    j_key,
                    f"{j.name} ({j.code})",
                    cols,
                    level=0,
                    unfoldable=True,
                    unfolded=is_unfolded,
                )
            )

            if is_unfolded:
                for aml in jdata["amls"]:
                    sub_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl == "date":
                            sub_cols.append(self._make_str_col(aml.date.isoformat() if aml.date else "", c))
                        elif lbl == "move_name":
                            sub_cols.append(self._make_str_col(aml.move_id.name or "", c))
                        elif lbl == "account_code":
                            sub_cols.append(self._make_str_col(aml.account_id.code or "", c))
                        elif lbl == "partner_name":
                            sub_cols.append(self._make_str_col(aml.partner_id.name or "", c))
                        elif lbl == "label":
                            sub_cols.append(self._make_str_col(aml.name or aml.move_id.ref or "", c))
                        elif lbl == "debit":
                            sub_cols.append(self._make_col(report, aml.debit, c))
                        elif lbl == "credit":
                            sub_cols.append(self._make_col(report, aml.credit, c))
                        elif lbl == "balance":
                            sub_cols.append(self._make_col(report, aml.balance, c))
                        else:
                            sub_cols.append(self._make_col(report, 0.0, c))
                    lines.append(
                        self._make_line(
                            f"ja_aml:{aml.id}",
                            aml.move_id.name or str(aml.id),
                            sub_cols,
                            level=1,
                            parent_id=j_key,
                        )
                    )

                for tid, tdata in jdata["taxes"].items():
                    t_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl == "label":
                            t_cols.append(
                                self._make_str_col(
                                    _("Tax Summary (Base: %s)", report._format_figure(tdata["base"], "monetary")),
                                    c,
                                )
                            )
                        elif lbl == "balance":
                            t_cols.append(self._make_col(report, tdata["tax"], c))
                        elif lbl in ("date", "move_name", "account_code", "partner_name"):
                            t_cols.append(self._make_str_col("", c))
                        else:
                            t_cols.append(self._make_col(report, 0.0, c))
                    lines.append(
                        self._make_line(
                            f"ja_tax:{jid}:{tid}",
                            _("Tax: %s", tdata["name"]),
                            t_cols,
                            level=1,
                            parent_id=j_key,
                        )
                    )

        tot_cols = []
        for c in options["columns"]:
            lbl = c["expression_label"]
            if lbl in ("date", "move_name", "account_code", "partner_name", "label"):
                tot_cols.append(self._make_str_col("", c))
            elif lbl == "debit":
                tot_cols.append(self._make_col(report, tot_deb, c))
            elif lbl == "credit":
                tot_cols.append(self._make_col(report, tot_cred, c))
            elif lbl == "balance":
                tot_cols.append(self._make_col(report, tot_deb - tot_cred, c))
            else:
                tot_cols.append(self._make_col(report, 0.0, c))
        lines.append(self._make_line("ja_total", _("Total"), tot_cols, level=0))
        return lines
