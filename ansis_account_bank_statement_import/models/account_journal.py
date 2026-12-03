# -*- coding: utf-8 -*-
import base64

from odoo import Command, _, models
from odoo.exceptions import UserError


class AccountJournal(models.Model):
    _inherit = "account.journal"

    def _get_bank_statements_available_sources(self):
        sources = super()._get_bank_statements_available_sources()
        if not any(code == "file_import" for code, _label in sources):
            sources.append(("file_import", _("File Import")))
        return sources

    def _get_bank_statements_available_import_formats(self):
        """Extension hook for supported bank statement file formats."""
        return []

    def _parse_file(self, data_file, filename="", **kwargs):
        """Pluggable statement parser hook.

        Format modules (CSV/XLSX, OFX, QIF, CAMT.053) override this method,
        parse supported files, or delegate unknown formats via super().
        """
        formats = ", ".join(self._get_bank_statements_available_import_formats()) or _("none installed")
        raise UserError(
            _(
                "Cannot parse '%(file)s'. Supported formats: %(formats)s.",
                file=filename or _("file"),
                formats=formats,
            )
        )

    def _find_partner_for_statement_line(self, tx_vals):
        """Match partner by bank account number first, then exact partner name."""
        account_number = tx_vals.get("account_number")
        if account_number:
            partner_bank = self.env["res.partner.bank"].search(
                [
                    ("acc_number", "=", account_number),
                    "|",
                    ("company_id", "=", False),
                    ("company_id", "=", self.company_id.id),
                ],
                limit=1,
            )
            if partner_bank and partner_bank.partner_id:
                return partner_bank.partner_id.id

        partner_name = tx_vals.get("partner_name")
        if partner_name:
            partner = self.env["res.partner"].search(
                [
                    ("name", "=ilike", partner_name.strip()),
                    "|",
                    ("company_id", "=", False),
                    ("company_id", "=", self.company_id.id),
                ],
                limit=1,
            )
            if partner:
                return partner.id
        return False

    def _action_after_import(self):
        self.ensure_one()
        if hasattr(self, "action_open_reconcile"):
            return self.action_open_reconcile()
        return {
            "type": "ir.actions.act_window",
            "name": _("Bank Transactions"),
            "res_model": "account.bank.statement.line",
            "view_mode": "list,form",
            "domain": [("journal_id", "=", self.id)],
        }

    def _import_bank_statement(
        self,
        attachments,
        statement_name=False,
        create_statement=True,
        **kwargs,
    ):
        """Parse attachment(s) and create non-duplicate bank statement lines."""
        self.ensure_one()
        if self.type not in ("bank", "cash", "credit"):
            raise UserError(
                _("Bank statements can only be imported into Bank, Cash, or Credit Card journals.")
            )

        Statement = self.env["account.bank.statement"]
        StatementLine = self.env["account.bank.statement.line"]

        created_statements = Statement
        created_lines = StatementLine
        skipped_duplicates = 0
        journal_currency = self.currency_id or self.company_id.currency_id

        for attachment in attachments:
            raw_bytes = base64.b64decode(attachment.datas or b"")
            currency_code, _account_number, stmts_data = self._parse_file(
                raw_bytes,
                filename=attachment.name or "",
                **kwargs,
            )
            if currency_code and currency_code.upper() != journal_currency.name.upper():
                raise UserError(
                    _(
                        "The statement currency (%s) does not match the journal currency (%s).",
                        currency_code,
                        journal_currency.name,
                    )
                )

            for stmt_data in stmts_data:
                raw_txs = stmt_data.get("transactions", [])
                if not raw_txs:
                    continue

                scoped_uids = []
                for tx in raw_txs:
                    raw_uid = tx.get("unique_import_id")
                    if raw_uid:
                        scoped_uid = f"{self.id}-{raw_uid}"
                        tx["unique_import_id"] = scoped_uid
                        scoped_uids.append(scoped_uid)

                existing_uids = set()
                if scoped_uids:
                    existing_uids = set(
                        StatementLine.search(
                            [("unique_import_id", "in", scoped_uids)]
                        ).mapped("unique_import_id")
                    )

                new_txs = []
                seen_in_batch = set()
                for tx in raw_txs:
                    uid = tx.get("unique_import_id")
                    if uid and (uid in existing_uids or uid in seen_in_batch):
                        skipped_duplicates += 1
                        continue
                    if uid:
                        seen_in_batch.add(uid)
                    new_txs.append(tx)

                if not new_txs:
                    continue

                statement = False
                if create_statement:
                    stmt_vals = {
                        "name": statement_name or stmt_data.get("name") or attachment.name,
                        "journal_id": self.id,
                        "date": stmt_data.get("date") or max(t["date"] for t in new_txs),
                        "attachment_ids": [Command.link(attachment.id)],
                    }
                    if "balance_start" in stmt_data:
                        stmt_vals["balance_start"] = stmt_data["balance_start"]
                    if "balance_end_real" in stmt_data:
                        stmt_vals["balance_end_real"] = stmt_data["balance_end_real"]
                    statement = Statement.create(stmt_vals)
                    created_statements |= statement

                line_vals_list = []
                for seq, tx in enumerate(new_txs, start=1):
                    partner_id = tx.get("partner_id") or self._find_partner_for_statement_line(tx)
                    vals = {
                        "journal_id": self.id,
                        "statement_id": statement.id if statement else False,
                        "date": tx["date"],
                        "payment_ref": tx["payment_ref"],
                        "amount": tx["amount"],
                        "partner_id": partner_id or False,
                        "partner_name": tx.get("partner_name") or False,
                        "account_number": tx.get("account_number") or False,
                        "transaction_type": tx.get("transaction_type") or False,
                        "unique_import_id": tx.get("unique_import_id") or False,
                        "sequence": seq,
                    }
                    if tx.get("ref"):
                        vals["ref"] = tx["ref"]
                    if tx.get("foreign_currency_id"):
                        vals["foreign_currency_id"] = tx["foreign_currency_id"]
                        vals["amount_currency"] = tx["amount_currency"]
                    line_vals_list.append(vals)

                created_lines |= StatementLine.create(line_vals_list)

        return {
            "statement_ids": created_statements.ids,
            "line_ids": created_lines.ids,
            "imported_count": len(created_lines),
            "skipped_duplicates": skipped_duplicates,
        }

    def _get_import_wizard_context(self):
        return {"default_journal_id": self.id}

    def action_import_bank_statement(self):
        """Open the Bank Statement Import Wizard for this journal."""
        self.ensure_one()
        return {
            "name": _("Import Bank Statement"),
            "type": "ir.actions.act_window",
            "res_model": "account.bank.statement.import",
            "view_mode": "form",
            "target": "new",
            "context": self._get_import_wizard_context(),
        }

    def create_document_from_attachment(self, attachment_ids):
        """Handle dashboard file drop: import bank statements on bank/cash/credit journals."""
        self.ensure_one()
        if self.type not in ("bank", "cash", "credit"):
            return super().create_document_from_attachment(attachment_ids)

        attachments = self.env["ir.attachment"].browse(attachment_ids).exists()
        if not attachments:
            return self.action_import_bank_statement()

        try:
            res = self._import_bank_statement(attachments)
        except UserError:
            ctx = self._get_import_wizard_context()
            ctx["default_attachment_ids"] = [Command.set(attachments.ids)]
            return {
                "name": _("Import Bank Statement"),
                "type": "ir.actions.act_window",
                "res_model": "account.bank.statement.import",
                "view_mode": "form",
                "target": "new",
                "context": ctx,
            }

        if res["imported_count"] == 0 and res["skipped_duplicates"] > 0:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Bank Statement Import"),
                    "message": _(
                        "All %s transactions were already imported and skipped.",
                        res["skipped_duplicates"],
                    ),
                    "type": "warning",
                    "sticky": False,
                },
            }
        return self._action_after_import()
