# -*- coding: utf-8 -*-
from odoo import _, fields, models


class AnsisAgedPartnerBalanceReportHandler(models.AbstractModel):
    _name = "ansis.aged.partner.balance.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Aged Receivable / Payable Report Handler"

    def _account_type(self, report, options):
        at = options.get("account_type") or report.filter_account_type
        if at == "payable":
            return "liability_payable"
        return "asset_receivable"

    @staticmethod
    def _bucket_for_days(days_overdue):
        if days_overdue <= 0:
            return "period0"
        if days_overdue <= 30:
            return "period1"
        if days_overdue <= 60:
            return "period2"
        if days_overdue <= 90:
            return "period3"
        if days_overdue <= 120:
            return "period4"
        return "period5"

    def _dynamic_lines_generator(self, report, options):
        Aml = self.env["account.move.line"]
        period = options["column_groups"][0]
        as_of = (
            fields.Date.to_date(period.get("date_to"))
            if period.get("date_to")
            else fields.Date.context_today(self)
        )
        acct_type = self._account_type(report, options)
        sign = -1.0 if acct_type == "liability_payable" else 1.0
        unfolded_set = set(options.get("unfolded_lines") or [])
        unfold_all = bool(options.get("unfold_all"))
        search_q = (options.get("search") or "").lower()

        dom = report._get_period_domain(options, period, "from_beginning") + [
            ("account_id.account_type", "=", acct_type),
            ("reconciled", "=", False),
        ]
        amls = Aml.search(dom, order="partner_id asc, date_maturity asc, id asc")

        buckets_keys = ("period0", "period1", "period2", "period3", "period4", "period5", "total")
        by_partner = {}
        partner_objs = {}

        for aml in amls:
            residual = sign * aml.amount_residual
            if abs(residual) < 1e-6:
                continue
            partner = aml.partner_id
            pid = partner.id if partner else 0
            if search_q and search_q not in (partner.name or _("Unknown Partner")).lower():
                continue
            partner_objs[pid] = partner
            pdata = by_partner.setdefault(
                pid,
                {
                    "buckets": {k: 0.0 for k in buckets_keys},
                    "amls": [],
                },
            )
            ref_date = aml.date_maturity or aml.date or as_of
            days_overdue = (as_of - ref_date).days
            bkey = self._bucket_for_days(days_overdue)
            pdata["buckets"][bkey] += residual
            pdata["buckets"]["total"] += residual
            pdata["amls"].append((aml, bkey, residual))

        lines = []
        grand_totals = {k: 0.0 for k in buckets_keys}

        for pid in sorted(by_partner.keys(), key=lambda i: (partner_objs[i].name or "zzz").lower()):
            partner = partner_objs[pid]
            pdata = by_partner[pid]
            for k in buckets_keys:
                grand_totals[k] += pdata["buckets"][k]

            line_key = f"aged_p:{pid}"
            is_unfolded = unfold_all or (line_key in unfolded_set)

            cols = []
            for c in options["columns"]:
                lbl = c["expression_label"]
                if lbl in ("invoice_date", "due_date", "account_name"):
                    cols.append(self._make_str_col("", c))
                elif lbl in pdata["buckets"]:
                    cols.append(self._make_col(report, pdata["buckets"][lbl], c, auditable=True))
                else:
                    cols.append(self._make_col(report, 0.0, c))

            lines.append(
                self._make_line(
                    line_key,
                    partner.display_name if partner else _("Unknown Partner"),
                    cols,
                    level=1,
                    unfoldable=True,
                    unfolded=is_unfolded,
                )
            )

            if is_unfolded:
                for aml, bkey, residual in pdata["amls"]:
                    aml_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl == "invoice_date":
                            aml_cols.append(self._make_str_col((aml.invoice_date or aml.date).isoformat() if (aml.invoice_date or aml.date) else "", c))
                        elif lbl == "due_date":
                            aml_cols.append(self._make_str_col(aml.date_maturity.isoformat() if aml.date_maturity else "", c))
                        elif lbl == "account_name":
                            aml_cols.append(self._make_str_col(aml.account_id.code or "", c))
                        elif lbl == bkey or lbl == "total":
                            aml_cols.append(self._make_col(report, residual, c, auditable=True))
                        elif lbl in buckets_keys:
                            aml_cols.append(self._make_col(report, 0.0, c, blank_if_zero=True))
                        else:
                            aml_cols.append(self._make_col(report, 0.0, c))
                    lines.append(
                        self._make_line(
                            f"aged_aml:{aml.id}",
                            aml.move_id.name or aml.name or str(aml.id),
                            aml_cols,
                            level=3,
                            parent_id=line_key,
                        )
                    )

        total_cols = []
        for c in options["columns"]:
            lbl = c["expression_label"]
            if lbl in ("invoice_date", "due_date", "account_name"):
                total_cols.append(self._make_str_col("", c))
            elif lbl in grand_totals:
                total_cols.append(self._make_col(report, grand_totals[lbl], c))
            else:
                total_cols.append(self._make_col(report, 0.0, c))
        lines.append(self._make_line("aged_total", _("Total"), total_cols, level=0))
        return lines

    def _get_audit_domain(self, report, options, line_key, period, expression_label=None):
        acct_type = self._account_type(report, options)
        dom = report._get_period_domain(options, period, "from_beginning") + [
            ("account_id.account_type", "=", acct_type),
            ("reconciled", "=", False),
        ]
        if line_key.startswith("aged_p:"):
            pid = int(line_key.split(":")[1])
            dom.append(("partner_id", "=", pid if pid else False))
        elif line_key.startswith("aged_aml:"):
            dom = [("id", "=", int(line_key.split(":")[1]))]
        return dom
