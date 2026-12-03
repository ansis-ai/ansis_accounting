# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class AccountBankStatementImport(models.TransientModel):
    _name = "account.bank.statement.import"
    _description = "Import Bank Statement"

    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        required=True,
        domain="[('type', 'in', ('bank', 'cash', 'credit'))]",
        default=lambda self: self.env.context.get("default_journal_id"),
    )
    attachment_ids = fields.Many2many(
        "ir.attachment",
        string="Files",
        required=True,
        help="Upload one or more bank statement files.",
    )
    create_statement = fields.Boolean(
        string="Create Statement Record",
        default=True,
    )
    statement_name = fields.Char(string="Statement Reference")

    def _get_import_kwargs(self):
        return {
            "statement_name": self.statement_name or False,
            "create_statement": self.create_statement,
        }

    def import_file(self):
        self.ensure_one()
        if not self.attachment_ids:
            raise UserError(_("Please upload at least one bank statement file."))

        res = self.journal_id._import_bank_statement(
            self.attachment_ids,
            **self._get_import_kwargs(),
        )

        if res["imported_count"] == 0:
            msg = (
                _(
                    "All %s transactions were already imported and skipped.",
                    res["skipped_duplicates"],
                )
                if res["skipped_duplicates"]
                else _("No new bank statement transactions were imported.")
            )
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Bank Statement Import"),
                    "message": msg,
                    "type": "warning",
                    "sticky": False,
                },
            }

        return self.journal_id._action_after_import()
