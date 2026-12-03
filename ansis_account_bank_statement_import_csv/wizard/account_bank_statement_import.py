# -*- coding: utf-8 -*-
import base64
from html import escape

from odoo import _, api, fields, models


class AccountBankStatementImport(models.TransientModel):
    _inherit = "account.bank.statement.import"

    template_id = fields.Many2one(
        "account.bank.statement.import.template",
        string="Bank Template",
        help="Leave blank to auto-detect from the file headers.",
    )
    save_as_default_template = fields.Boolean(
        string="Set as Journal Default Template",
        default=False,
    )

    # Custom inline mapping overrides
    use_custom_mapping = fields.Boolean(
        string="Custom Column Mapping",
        default=False,
    )
    custom_delimiter = fields.Char(string="Delimiter", default=",")
    custom_date_format = fields.Char(string="Date Format", default="%Y-%m-%d")
    custom_skip_rows = fields.Integer(string="Skip Rows", default=0)
    custom_auto_detect_header = fields.Boolean(string="Auto-Detect Header", default=True)
    custom_amount_mode = fields.Selection(
        selection=[
            ("signed", "Single Signed Amount Column"),
            ("debit_credit", "Separate Debit & Credit Columns"),
        ],
        string="Amount Mode",
        default="signed",
    )
    custom_invert_sign = fields.Boolean(string="Invert Sign", default=False)
    custom_date_column = fields.Char(string="Date Column", default="Date")
    custom_label_column = fields.Char(string="Label Column", default="Label,Description")
    custom_amount_column = fields.Char(string="Amount Column", default="Amount")
    custom_debit_column = fields.Char(string="Debit Column", default="Debit")
    custom_credit_column = fields.Char(string="Credit Column", default="Credit")
    custom_partner_column = fields.Char(string="Partner Column")
    custom_ref_column = fields.Char(string="Reference Column")
    custom_balance_column = fields.Char(string="Balance Column")
    save_new_template_name = fields.Char(
        string="Save Mapping as New Template",
        help="Enter a name to save this custom column mapping for future imports.",
    )

    # Preview fields
    detected_headers = fields.Char(
        string="Detected Columns",
        compute="_compute_preview",
    )
    preview_row_count = fields.Integer(
        string="Rows Detected",
        compute="_compute_preview",
    )
    preview_error = fields.Char(
        string="Preview Warning",
        compute="_compute_preview",
    )
    preview_html = fields.Html(
        string="File Preview",
        compute="_compute_preview",
        sanitize=False,
    )

    @api.onchange("template_id")
    def _onchange_template_id(self):
        if self.template_id:
            t = self.template_id
            self.custom_delimiter = t.delimiter
            self.custom_date_format = t.date_format
            self.custom_skip_rows = t.skip_rows
            self.custom_auto_detect_header = t.auto_detect_header
            self.custom_amount_mode = t.amount_mode
            self.custom_invert_sign = t.invert_sign
            self.custom_date_column = t.date_column
            self.custom_label_column = t.label_column
            self.custom_amount_column = t.amount_column
            self.custom_debit_column = t.debit_column
            self.custom_credit_column = t.credit_column
            self.custom_partner_column = t.partner_column
            self.custom_ref_column = t.ref_column
            self.custom_balance_column = t.balance_column

    def _build_custom_template_vals(self):
        self.ensure_one()
        return {
            "name": self.save_new_template_name or _("Custom Mapping"),
            "company_id": self.journal_id.company_id.id or self.env.company.id,
            "delimiter": self.custom_delimiter or ",",
            "date_format": self.custom_date_format or "%Y-%m-%d",
            "skip_rows": self.custom_skip_rows or 0,
            "auto_detect_header": self.custom_auto_detect_header,
            "amount_mode": self.custom_amount_mode or "signed",
            "invert_sign": self.custom_invert_sign,
            "date_column": self.custom_date_column or "Date",
            "label_column": self.custom_label_column or "Label,Description",
            "amount_column": self.custom_amount_column or "Amount",
            "debit_column": self.custom_debit_column or "Debit",
            "credit_column": self.custom_credit_column or "Credit",
            "partner_column": self.custom_partner_column or False,
            "ref_column": self.custom_ref_column or False,
            "balance_column": self.custom_balance_column or False,
        }

    def _resolve_preview_template(self):
        self.ensure_one()
        Template = self.env["account.bank.statement.import.template"]
        if self.use_custom_mapping:
            return Template.new(self._build_custom_template_vals())
        if self.template_id:
            return self.template_id
        if self.journal_id and self.journal_id.statement_import_template_id:
            return self.journal_id.statement_import_template_id
        return self.env.ref(
            "ansis_account_bank_statement_import_csv.template_generic_csv",
            raise_if_not_found=False,
        )

    @api.depends(
        "attachment_ids",
        "template_id",
        "journal_id",
        "use_custom_mapping",
        "custom_delimiter",
        "custom_date_format",
        "custom_skip_rows",
        "custom_auto_detect_header",
        "custom_amount_mode",
        "custom_date_column",
        "custom_label_column",
        "custom_amount_column",
        "custom_debit_column",
        "custom_credit_column",
    )
    def _compute_preview(self):
        for wizard in self:
            wizard.detected_headers = ""
            wizard.preview_row_count = 0
            wizard.preview_error = ""
            wizard.preview_html = False

            att = wizard.attachment_ids[:1]
            if not att or not att.datas:
                continue

            raw_bytes = base64.b64decode(att.datas)
            filename = att.name or "statement.csv"

            tmpl = wizard._resolve_preview_template()
            if not wizard.use_custom_mapping and not wizard.template_id and wizard.journal_id:
                detected = wizard.journal_id._detect_best_import_template(filename, raw_bytes)
                if detected:
                    tmpl = detected

            if not tmpl:
                continue

            try:
                preview = tmpl.extract_preview_data(filename, raw_bytes, max_rows=8)
            except Exception as err:
                wizard.preview_error = str(err)
                continue

            headers = preview.get("headers") or []
            sample_rows = preview.get("sample_rows") or []
            wizard.detected_headers = ", ".join(headers)
            wizard.preview_row_count = preview.get("total_raw_rows", 0)

            if not headers and not sample_rows:
                continue

            th_cells = "".join(
                f"<th class='text-nowrap px-2 py-1'>{escape(str(h))}</th>"
                for h in headers
            )
            body_rows = []
            for row in sample_rows:
                tds = "".join(
                    f"<td class='text-nowrap px-2 py-1'>{escape(str(row[i] if i < len(row) else ''))}</td>"
                    for i in range(len(headers))
                )
                body_rows.append(f"<tr>{tds}</tr>")

            wizard.preview_html = (
                "<div class='table-responsive' style='max-height: 240px;'>"
                "<table class='table table-sm table-bordered table-striped mb-0'>"
                f"<thead><tr>{th_cells}</tr></thead>"
                f"<tbody>{''.join(body_rows)}</tbody>"
                "</table></div>"
            )

    def _get_import_kwargs(self):
        kwargs = super()._get_import_kwargs()
        Template = self.env["account.bank.statement.import.template"]
        chosen_template = None

        if self.use_custom_mapping:
            vals = self._build_custom_template_vals()
            if self.save_new_template_name:
                chosen_template = Template.create(vals)
                self.template_id = chosen_template
            else:
                chosen_template = Template.new(vals)
        elif self.template_id:
            chosen_template = self.template_id

        if self.save_as_default_template and chosen_template and chosen_template.id:
            self.journal_id.statement_import_template_id = chosen_template

        kwargs["template"] = chosen_template
        return kwargs
