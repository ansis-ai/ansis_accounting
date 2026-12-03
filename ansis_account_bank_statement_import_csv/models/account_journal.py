# -*- coding: utf-8 -*-
import os

from odoo import _, fields, models
from odoo.exceptions import UserError


class AccountJournal(models.Model):
    _inherit = "account.journal"

    statement_import_template_id = fields.Many2one(
        "account.bank.statement.import.template",
        string="Default Import Template",
        help="Default CSV/XLSX column mapping template when importing bank statements.",
    )

    def _get_bank_statements_available_sources(self):
        sources = super()._get_bank_statements_available_sources()
        return [
            (code, _("File Import (CSV, XLSX)") if code == "file_import" else label)
            for code, label in sources
        ]

    def _get_bank_statements_available_import_formats(self):
        formats = super()._get_bank_statements_available_import_formats()
        for fmt in ("CSV", "XLSX", "XLS"):
            if fmt not in formats:
                formats.append(fmt)
        return formats

    def _detect_best_import_template(self, filename, data_bytes):
        """Select the highest-scoring active template for the uploaded file headers."""
        Template = self.env["account.bank.statement.import.template"]
        templates = Template.search(
            [
                ("active", "=", True),
                "|",
                ("company_id", "=", False),
                ("company_id", "=", self.company_id.id),
            ],
            order="sequence asc, id asc",
        )
        best_template = False
        best_score = 0
        for tmpl in templates:
            try:
                preview = tmpl.extract_preview_data(filename, data_bytes, max_rows=1)
                score = tmpl.matches_headers(preview.get("headers", []))
            except Exception:
                continue
            if score > best_score:
                best_score = score
                best_template = tmpl
        return best_template or self.env.ref(
            "ansis_account_bank_statement_import_csv.template_generic_csv",
            raise_if_not_found=False,
        )

    def _parse_file(self, data_file, filename="", template=None, **kwargs):
        self.ensure_one()
        ext = os.path.splitext(filename or "")[1].lower()
        is_tabular = ext in (".csv", ".txt", ".tsv", ".xlsx", ".xlsm", ".xls")
        is_magic_excel = (
            data_file[:4] == b"PK\x03\x04"
            or data_file[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        )
        if not is_tabular and not is_magic_excel:
            if not ext and template is not None:
                is_tabular = True
            else:
                return super()._parse_file(data_file, filename=filename, **kwargs)

        chosen_template = (
            template
            or self.statement_import_template_id
            or self._detect_best_import_template(filename, data_file)
        )
        if not chosen_template:
            raise UserError(
                _("No bank statement import template is configured or available.")
            )
        return chosen_template.parse_tabular_file(filename, data_file, journal=self)

    def _get_import_wizard_context(self):
        ctx = super()._get_import_wizard_context()
        ctx["default_template_id"] = self.statement_import_template_id.id or False
        return ctx
