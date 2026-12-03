# -*- coding: utf-8 -*-
from odoo import _, fields, models


class AnsisBankReconciliationReportHandler(models.AbstractModel):
    _name = "ansis.bank.reconciliation.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Bank Reconciliation Report Handler"

    def _dynamic_lines_generator(self, report, options):
        period = options["column_groups"][0]
        as_of = (
            fields.Date.to_date(period.get("date_to"))
            if period.get("date_to")
            else fields.Date.context_today(self)
        )

        j_dom = [
            ("company_id", "in", options["company_ids"]),
            ("type", "in", ("bank", "cash", "credit")),
        ]
        if options.get("selected_journal_ids"):
            j_dom.append(("id", "in", options["selected_journal_ids"]))
        journals = self.env["account.journal"].search(j_dom, order="sequence asc, name asc")

        Aml = self.env["account.move.line"]
        StLine = self.env["account.bank.statement.line"]
        lines = []

        for journal in journals:
            j_key = f"bank_rec_j:{journal.id}"

            # 1. GL Balance on journal's default liquidity account
            gl_bal = 0.0
            if journal.default_account_id:
                agg = Aml._read_group(
                    domain=[
                        ("company_id", "=", journal.company_id.id),
                        ("account_id", "=", journal.default_account_id.id),
                        ("date", "<=", as_of),
                        ("parent_state", "=", "posted"),
                    ],
                    aggregates=["balance:sum"],
                )
                gl_bal = float(agg[0][0] or 0.0) if agg else 0.0

            # 2. Unreconciled statement lines (positive = deposits not yet matched, negative = withdrawals)
            unrec_lines = StLine.search(
                [
                    ("journal_id", "=", journal.id),
                    ("date", "<=", as_of),
                    ("move_id.state", "=", "posted"),
                    ("is_reconciled", "=", False),
                ]
            )
            unrec_total = sum(unrec_lines.mapped("amount"))

            # 3. Last statement ending balance up to as_of
            last_stmt = self.env["account.bank.statement"].search(
                [
                    ("journal_id", "=", journal.id),
                    ("date", "<=", as_of),
                ],
                order="date desc, id desc",
                limit=1,
            )
            stmt_bal = last_stmt.balance_end_real if last_stmt else gl_bal

            # 4. Outstanding receipts/payments on journal payment method accounts
            out_accounts = (
                journal._get_journal_inbound_outstanding_payment_accounts()
                | journal._get_journal_outbound_outstanding_payment_accounts()
            )
            out_bal = 0.0
            if out_accounts:
                out_agg = Aml._read_group(
                    domain=[
                        ("company_id", "=", journal.company_id.id),
                        ("account_id", "in", out_accounts.ids),
                        ("date", "<=", as_of),
                        ("parent_state", "=", "posted"),
                        ("reconciled", "=", False),
                    ],
                    aggregates=["balance:sum"],
                )
                out_bal = float(out_agg[0][0] or 0.0) if out_agg else 0.0

            unexplained = (gl_bal + out_bal) - stmt_bal

            col_meta = options["columns"][0]
            lines.append(
                self._make_line(
                    j_key,
                    journal.display_name,
                    [self._make_col(report, gl_bal, col_meta, auditable=True)],
                    level=0,
                )
            )
            for sub_id, sub_label, sub_val, aud in (
                (f"{j_key}:gl", _("Balance in General Ledger"), gl_bal, True),
                (f"{j_key}:out", _("Outstanding Payments / Receipts"), out_bal, False),
                (f"{j_key}:unrec", _("Unreconciled Bank Statement Lines (%s)", len(unrec_lines)), unrec_total, False),
                (f"{j_key}:stmt", _("Last Bank Statement Ending Balance"), stmt_bal, False),
                (f"{j_key}:diff", _("Unexplained Difference"), unexplained, False),
            ):
                lines.append(
                    self._make_line(
                        sub_id,
                        sub_label,
                        [self._make_col(report, sub_val, col_meta, auditable=aud)],
                        level=2,
                        parent_id=j_key,
                    )
                )

        return lines

    def _get_audit_domain(self, report, options, line_key, period, expression_label=None):
        if line_key.startswith("bank_rec_j:"):
            parts = line_key.split(":")
            j_id = int(parts[1])
            journal = self.env["account.journal"].browse(j_id).exists()
            as_of = (
                fields.Date.to_date(period.get("date_to"))
                if period.get("date_to")
                else fields.Date.context_today(self)
            )
            if journal and journal.default_account_id:
                return [
                    ("company_id", "=", journal.company_id.id),
                    ("account_id", "=", journal.default_account_id.id),
                    ("date", "<=", as_of),
                    ("parent_state", "=", "posted"),
                ]
        return None
