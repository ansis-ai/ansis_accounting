# -*- coding: utf-8 -*-
from odoo import _, models


class AnsisGenericTaxReportHandler(models.AbstractModel):
    _name = "ansis.generic.tax.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Generic Tax Report Handler"

    def _get_custom_buttons(self, report, options):
        return [
            {
                "key": "closing_entry",
                "name": _("Closing Entry"),
                "primary": True,
            }
        ]

    def _button_closing_entry(self, report, options):
        date_opts = options.get("date") or {}
        return {
            "name": _("Tax Closing Entry"),
            "type": "ir.actions.act_window",
            "res_model": "account.tax.closing.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_company_id": (options.get("company_ids") or [self.env.company.id])[0],
                "default_date_from": date_opts.get("date_from"),
                "default_date_to": date_opts.get("date_to"),
                "default_report_id": report.id,
            },
        }

    def _dynamic_lines_generator(self, report, options):
        # If the report (or country variant like l10n_sg.tax_report) defines declarative lines,
        # delegate execution to the declarative tax_tags/aggregation engine!
        if report.line_ids:
            return None

        Aml = self.env["account.move.line"]
        per_group_data = {}

        for grp in options["column_groups"]:
            dom = report._get_period_domain(options, grp, "strict_range")
            # Tax lines have tax_line_id set; base lines have tax_ids set
            tax_lines = Aml.search(dom + [("tax_line_id", "!=", False)])
            base_lines = Aml.search(dom + [("tax_ids", "!=", False)])

            tax_totals = {}  # tax_id -> {"net": float, "tax": float}
            for line in base_lines:
                sign = -1.0 if line.move_id.move_type in ("out_invoice", "out_refund") else 1.0
                for tax in line.tax_ids:
                    entry = tax_totals.setdefault(tax.id, {"net": 0.0, "tax": 0.0})
                    entry["net"] += sign * (-line.balance if sign < 0 else line.balance)

            for line in tax_lines:
                tax = line.tax_line_id
                sign = -1.0 if tax.type_tax_use == "sale" else 1.0
                entry = tax_totals.setdefault(tax.id, {"net": 0.0, "tax": 0.0})
                entry["tax"] += sign * line.balance

            per_group_data[grp["key"]] = tax_totals

        all_tax_ids = sorted(
            {tid for gmap in per_group_data.values() for tid in gmap.keys()}
        )
        taxes = self.env["account.tax"].with_context(active_test=False).browse(all_tax_ids)

        sale_taxes = taxes.filtered(lambda t: t.type_tax_use == "sale").sorted("sequence")
        purchase_taxes = taxes.filtered(lambda t: t.type_tax_use == "purchase").sorted("sequence")

        lines = []
        for section_key, section_title, section_taxes in (
            ("tax_sec_sale", _("Sales"), sale_taxes),
            ("tax_sec_purchase", _("Purchases"), purchase_taxes),
        ):
            sec_cols = []
            for c in options["columns"]:
                if c.get("is_growth"):
                    sec_cols.append(self._make_col(report, 0.0, c))
                    continue
                gkey = c["column_group_key"]
                lbl = c["expression_label"]
                total = sum(
                    per_group_data.get(gkey, {}).get(t.id, {}).get(lbl, 0.0)
                    for t in section_taxes
                )
                sec_cols.append(self._make_col(report, total, c, auditable=False))
            lines.append(self._make_line(section_key, section_title, sec_cols, level=0))

            for tax in section_taxes:
                t_cols = []
                for c in options["columns"]:
                    if c.get("is_growth"):
                        t_cols.append(self._make_col(report, 0.0, c))
                        continue
                    gkey = c["column_group_key"]
                    lbl = c["expression_label"]
                    val = per_group_data.get(gkey, {}).get(tax.id, {}).get(lbl, 0.0)
                    t_cols.append(self._make_col(report, val, c, auditable=True))
                lines.append(
                    self._make_line(
                        f"tax_id:{tax.id}",
                        tax.display_name,
                        t_cols,
                        level=2,
                        parent_id=section_key,
                    )
                )

        return lines

    def _get_audit_domain(self, report, options, line_key, period, expression_label=None):
        if not line_key.startswith("tax_id:"):
            return None
        tax_id = int(line_key.split(":")[1])
        dom = report._get_period_domain(options, period, "strict_range")
        if expression_label == "net":
            return dom + [("tax_ids", "in", [tax_id])]
        return dom + [("tax_line_id", "=", tax_id)]
