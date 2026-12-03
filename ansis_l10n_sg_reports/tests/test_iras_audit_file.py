# -*- coding: utf-8 -*-
from datetime import date
from lxml import etree

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestIrasAuditFile(AccountTestInvoicingCommon):
    @classmethod
    @AccountTestInvoicingCommon.setup_country("sg")
    def setUpClass(cls):
        super().setUpClass()
        cls.company_data["company"].write(
            {
                "name": "ANSIS SG Test Pte Ltd",
                "l10n_sg_unique_entity_number": "202012345A",
                "vat": "M90312345A",
            }
        )

    def test_iaf_xml_generation_xsd_and_gst_f5_report(self):
        comp = self.company_data["company"]
        inv = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 5, 10),
            amounts=[1000.0],
            taxes=self.company_data["default_tax_sale"],
            post=True,
        )
        bill = self.init_invoice(
            "in_invoice",
            partner=self.partner_b,
            invoice_date=date(2025, 5, 15),
            amounts=[400.0],
            taxes=self.company_data["default_tax_purchase"],
            post=True,
        )
        self.assertEqual(inv.state, "posted")
        self.assertEqual(bill.state, "posted")

        rep = self.env.ref("ansis_l10n_sg_reports.iras_audit_file_report")
        Report = self.env["account.report"].with_company(comp)
        info = Report.get_report_information(
            rep.id,
            {
                "company_ids": [comp.id],
                "date": {"filter": "custom", "date_from": "2025-05-01", "date_to": "2025-05-31"},
            },
        )
        self.assertEqual(len(info["lines"]), 3)

        xml_bytes = self.env["l10n_sg.iras.audit.file.handler"].generate_iaf_xml(
            info["options"],
            validate_xsd=True,
        )
        root = etree.fromstring(xml_bytes)
        self.assertEqual(root.findtext("CompInfo/CompanyUEN"), "202012345A")
        self.assertEqual(root.findtext("CompInfo/GSTNo"), "M90312345A")
        self.assertEqual(root.find("Supply").get("TransactionCountTotal"), "1")
        self.assertEqual(root.find("Purchase").get("TransactionCountTotal"), "1")
        self.assertGreater(int(root.find("GLData").get("TransactionCountTotal")), 0)

        # Verify native l10n_sg GST F5 report evaluates cleanly via ansis_accountant
        f5 = self.env.ref("l10n_sg.tax_report", raise_if_not_found=False)
        if f5:
            f5_info = Report.get_report_information(
                f5.id,
                {
                    "company_ids": [comp.id],
                    "date": {"filter": "custom", "date_from": "2025-05-01", "date_to": "2025-05-31"},
                },
            )
            self.assertTrue(len(f5_info["lines"]) > 0)
