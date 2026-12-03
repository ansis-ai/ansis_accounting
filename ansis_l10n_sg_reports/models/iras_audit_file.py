# -*- coding: utf-8 -*-
from datetime import date
import json
from urllib.parse import quote

from lxml import etree

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import file_open


class L10nSgIrasAuditFileHandler(models.AbstractModel):
    """Singapore IRAS Audit File (IAF v2.0.0) report handler and XML generator."""

    _name = "l10n_sg.iras.audit.file.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Singapore IRAS Audit File (IAF) Report Handler"

    def _get_custom_buttons(self, report, options):
        return [
            {
                "key": "export_iaf_xml",
                "name": _("Export IAF (XML)"),
                "primary": True,
            }
        ]

    @api.model
    def _collect_iaf_sections(self, options):
        period = options["column_groups"][0]
        d_from = (
            fields.Date.to_date(period.get("date_from"))
            if period.get("date_from")
            else date.today().replace(month=1, day=1)
        )
        d_to = (
            fields.Date.to_date(period.get("date_to"))
            if period.get("date_to")
            else fields.Date.context_today(self)
        )
        comp_id = options["company_ids"][0] if options.get("company_ids") else self.env.company.id
        company = self.env["res.company"].browse(comp_id)
        comp_curr = company.currency_id

        MoveLine = self.env["account.move.line"]

        def _extract_trade_lines(move_types):
            dom = [
                ("company_id", "=", company.id),
                ("parent_state", "=", "posted"),
                ("move_id.move_type", "in", move_types),
                ("date", ">=", d_from),
                ("date", "<=", d_to),
                ("display_type", "not in", ("line_section", "line_note")),
                ("tax_line_id", "=", False),
                ("account_id.account_type", "not in", ("asset_receivable", "liability_payable")),
            ]
            amls = MoveLine.search(dom, order="date asc, move_id asc, id asc")
            rows = []
            line_counter = {}
            tot_sgd = 0.0
            tot_gst_sgd = 0.0
            is_purchase = move_types[0].startswith("in_")

            for aml in amls:
                move = aml.move_id
                seq = line_counter.get(move.id, 0) + 1
                line_counter[move.id] = seq

                sign = 1.0 if is_purchase else -1.0
                base_sgd = comp_curr.round(sign * aml.balance)

                gst_sgd = 0.0
                gst_fcy = 0.0
                base_fcy = aml.amount_currency * sign if aml.currency_id and aml.currency_id != comp_curr else 0.0
                tax_code = ""

                if aml.tax_ids:
                    tax_code = ", ".join(aml.tax_ids.mapped("name"))[:20]
                    res = aml.tax_ids._origin.compute_all(
                        aml.price_unit,
                        currency=aml.currency_id or comp_curr,
                        quantity=aml.quantity,
                        product=aml.product_id,
                        partner=move.partner_id,
                        is_refund=move.move_type in ("out_refund", "in_refund"),
                    )
                    line_tax_curr = sum(t["amount"] for t in res.get("taxes", []))
                    # Convert tax amount to SGD using exact move FX ratio if non-zero
                    if move.move_type in ("out_refund", "in_refund"):
                        line_tax_curr = -line_tax_curr
                    if aml.currency_id and aml.currency_id != comp_curr:
                        gst_fcy = aml.currency_id.round(line_tax_curr)
                        gst_sgd = comp_curr.round(
                            aml.currency_id._convert(gst_fcy, comp_curr, company, move.date or d_to)
                        )
                    else:
                        gst_sgd = comp_curr.round(line_tax_curr)

                tot_sgd = comp_curr.round(tot_sgd + base_sgd)
                tot_gst_sgd = comp_curr.round(tot_gst_sgd + gst_sgd)
                partner = move.partner_id
                fcy_code = (
                    aml.currency_id.name
                    if aml.currency_id and aml.currency_id != comp_curr
                    else "NA"
                )
                rows.append(
                    {
                        "partner_name": partner.name or "Walk-In",
                        "partner_uen": getattr(partner, "l10n_sg_unique_entity_number", "") or partner.company_registry or "",
                        "country": partner.country_id.code or "SG",
                        "invoice_date": (move.invoice_date or move.date or d_to).isoformat(),
                        "invoice_no": move.name or "",
                        "permit_no": getattr(move, "l10n_sg_permit_number", "") or "",
                        "line_no": seq,
                        "description": (aml.name or aml.product_id.name or move.name or "Item")[:250],
                        "value_sgd": base_sgd,
                        "gst_sgd": gst_sgd,
                        "tax_code": tax_code or "OS",
                        "fcy_code": fcy_code,
                        "value_fcy": base_fcy if fcy_code != "NA" else 0.0,
                        "gst_fcy": gst_fcy if fcy_code != "NA" else 0.0,
                    }
                )
            return rows, tot_sgd, tot_gst_sgd

        purchases, pur_tot, pur_gst = _extract_trade_lines(("in_invoice", "in_refund"))
        supplies, sup_tot, sup_gst = _extract_trade_lines(("out_invoice", "out_refund"))

        gl_dom = [
            ("company_id", "=", company.id),
            ("parent_state", "=", "posted"),
            ("date", ">=", d_from),
            ("date", "<=", d_to),
            ("display_type", "not in", ("line_section", "line_note")),
        ]
        gl_amls = MoveLine.search(gl_dom, order="date asc, move_id asc, id asc")
        gl_rows = []
        tot_debit = 0.0
        tot_credit = 0.0
        running = 0.0
        for aml in gl_amls:
            tot_debit = comp_curr.round(tot_debit + aml.debit)
            tot_credit = comp_curr.round(tot_credit + aml.credit)
            running = comp_curr.round(running + aml.balance)
            gl_rows.append(
                {
                    "date": aml.date.isoformat(),
                    "account_code": aml.account_id.code or "",
                    "account_name": aml.account_id.name or "",
                    "description": (aml.name or aml.move_id.ref or aml.move_id.name or "")[:250],
                    "partner_name": aml.partner_id.name or "",
                    "tx_id": str(aml.move_id.id),
                    "source_doc": aml.move_id.name or "",
                    "source_type": aml.journal_id.code or "MISC",
                    "debit": comp_curr.round(aml.debit),
                    "credit": comp_curr.round(aml.credit),
                    "balance": running,
                }
            )

        return {
            "company": company,
            "date_from": d_from,
            "date_to": d_to,
            "purchases": purchases,
            "purchase_total_sgd": pur_tot,
            "purchase_gst_sgd": pur_gst,
            "supplies": supplies,
            "supply_total_sgd": sup_tot,
            "supply_gst_sgd": sup_gst,
            "gl_rows": gl_rows,
            "gl_debit": tot_debit,
            "gl_credit": tot_credit,
        }

    def _dynamic_lines_generator(self, report, options):
        data = self._collect_iaf_sections(options)
        cols_meta = options["columns"]

        def _row(key, label, cnt, amt1, amt2):
            cols = []
            for c in cols_meta:
                lbl = c["expression_label"]
                if lbl == "count":
                    cols.append(self._make_col(report, float(cnt), c))
                elif lbl == "amount_1":
                    cols.append(self._make_col(report, amt1, c))
                elif lbl == "amount_2":
                    cols.append(self._make_col(report, amt2, c))
                else:
                    cols.append(self._make_col(report, 0.0, c))
            return self._make_line(key, label, cols, level=0)

        return [
            _row("iaf_supplies", _("Supplies (Sales & Credit Notes)"), len(data["supplies"]), data["supply_total_sgd"], data["supply_gst_sgd"]),
            _row("iaf_purchases", _("Purchases (Bills & Refunds)"), len(data["purchases"]), data["purchase_total_sgd"], data["purchase_gst_sgd"]),
            _row("iaf_gl", _("General Ledger Lines (Debit / Credit)"), len(data["gl_rows"]), data["gl_debit"], data["gl_credit"]),
        ]

    @api.model
    def generate_iaf_xml(self, options, validate_xsd=True):
        data = self._collect_iaf_sections(options)
        company = data["company"]
        today_str = fields.Date.context_today(self).isoformat()

        root = etree.Element("Company")

        comp_info = etree.SubElement(root, "CompInfo")
        etree.SubElement(comp_info, "CompanyName").text = company.name or ""
        etree.SubElement(comp_info, "CompanyUEN").text = (
            getattr(company, "l10n_sg_unique_entity_number", "") or company.company_registry or ""
        )
        etree.SubElement(comp_info, "GSTNo").text = company.vat or ""
        etree.SubElement(comp_info, "PeriodStart").text = data["date_from"].isoformat()
        etree.SubElement(comp_info, "PeriodEnd").text = data["date_to"].isoformat()
        etree.SubElement(comp_info, "IAFCreationDate").text = today_str
        etree.SubElement(comp_info, "ProductVersion").text = "Odoo 18.0 ANSIS"
        etree.SubElement(comp_info, "IAFVersion").text = "IAFv2.0.0"

        purchase_el = etree.SubElement(
            root,
            "Purchase",
            PurchaseTotalSGD=f"{data['purchase_total_sgd']:.2f}",
            GSTTotalSGD=f"{data['purchase_gst_sgd']:.2f}",
            TransactionCountTotal=str(len(data["purchases"])),
        )
        for p in data["purchases"]:
            pl = etree.SubElement(purchase_el, "PurchaseLines")
            etree.SubElement(pl, "SupplierName").text = p["partner_name"]
            etree.SubElement(pl, "SupplierUEN").text = p["partner_uen"]
            etree.SubElement(pl, "InvoiceDate").text = p["invoice_date"]
            etree.SubElement(pl, "InvoiceNo").text = p["invoice_no"]
            etree.SubElement(pl, "PermitNo").text = p["permit_no"]
            etree.SubElement(pl, "LineNo").text = str(p["line_no"])
            etree.SubElement(pl, "ProductDescription").text = p["description"]
            etree.SubElement(pl, "PurchaseValueSGD").text = f"{p['value_sgd']:.2f}"
            etree.SubElement(pl, "GSTValueSGD").text = f"{p['gst_sgd']:.2f}"
            etree.SubElement(pl, "TaxCode").text = p["tax_code"]
            etree.SubElement(pl, "FCYCode").text = p["fcy_code"]
            etree.SubElement(pl, "PurchaseFCY").text = f"{p['value_fcy']:.2f}"
            etree.SubElement(pl, "GSTFCY").text = f"{p['gst_fcy']:.2f}"

        supply_el = etree.SubElement(
            root,
            "Supply",
            SupplyTotalSGD=f"{data['supply_total_sgd']:.2f}",
            GSTTotalSGD=f"{data['supply_gst_sgd']:.2f}",
            TransactionCountTotal=str(len(data["supplies"])),
        )
        for s in data["supplies"]:
            sl = etree.SubElement(supply_el, "SupplyLines")
            etree.SubElement(sl, "CustomerName").text = s["partner_name"]
            etree.SubElement(sl, "CustomerUEN").text = s["partner_uen"]
            etree.SubElement(sl, "InvoiceDate").text = s["invoice_date"]
            etree.SubElement(sl, "InvoiceNo").text = s["invoice_no"]
            etree.SubElement(sl, "LineNo").text = str(s["line_no"])
            etree.SubElement(sl, "ProductDescription").text = s["description"]
            etree.SubElement(sl, "SupplyValueSGD").text = f"{s['value_sgd']:.2f}"
            etree.SubElement(sl, "GSTValueSGD").text = f"{s['gst_sgd']:.2f}"
            etree.SubElement(sl, "TaxCode").text = s["tax_code"]
            etree.SubElement(sl, "Country").text = s["country"]
            etree.SubElement(sl, "FCYCode").text = s["fcy_code"]
            etree.SubElement(sl, "SupplyFCY").text = f"{s['value_fcy']:.2f}"
            etree.SubElement(sl, "GSTFCY").text = f"{s['gst_fcy']:.2f}"

        gl_curr = company.currency_id.name or "SGD"
        gl_el = etree.SubElement(
            root,
            "GLData",
            TotalDebit=f"{data['gl_debit']:.2f}",
            TotalCredit=f"{data['gl_credit']:.2f}",
            TransactionCountTotal=str(len(data["gl_rows"])),
            GLTCurrency=gl_curr,
        )
        etree.SubElement(gl_el, "GLTCurrency").text = gl_curr
        for g in data["gl_rows"]:
            gl = etree.SubElement(gl_el, "GLDataLines")
            etree.SubElement(gl, "TransactionDate").text = g["date"]
            etree.SubElement(gl, "AccountID").text = g["account_code"]
            etree.SubElement(gl, "AccountName").text = g["account_name"]
            etree.SubElement(gl, "TransactionDescription").text = g["description"]
            etree.SubElement(gl, "Name").text = g["partner_name"]
            etree.SubElement(gl, "TransactionID").text = g["tx_id"]
            etree.SubElement(gl, "SourceDocumentID").text = g["source_doc"]
            etree.SubElement(gl, "SourceType").text = g["source_type"]
            etree.SubElement(gl, "Debit").text = f"{g['debit']:.2f}"
            etree.SubElement(gl, "Credit").text = f"{g['credit']:.2f}"
            etree.SubElement(gl, "Balance").text = f"{g['balance']:.2f}"

        if validate_xsd:
            with file_open("ansis_l10n_sg_reports/data/iras_audit_file.xsd", "rb") as xsd_fh:
                schema = etree.XMLSchema(etree.parse(xsd_fh))
            if not schema.validate(root):
                raise UserError(
                    _("IRAS Audit File XML failed XSD validation:\n%s", schema.error_log)
                )

        return etree.tostring(
            root,
            xml_declaration=True,
            encoding="UTF-8",
            pretty_print=True,
        )

    def _button_export_iaf_xml(self, report, options):
        # Validate before returning download URL
        self.generate_iaf_xml(options, validate_xsd=True)
        opts_param = quote(json.dumps(options, default=str))
        return {
            "type": "ir.actions.act_url",
            "url": f"/ansis_l10n_sg_reports/iaf/xml?report_id={report.id}&options={opts_param}",
            "target": "new",
        }
