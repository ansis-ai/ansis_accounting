# -*- coding: utf-8 -*-
import base64
from datetime import date
import io

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError
from odoo.tests import tagged

try:
    import openpyxl
except ImportError:
    openpyxl = None


@tagged("post_install", "-at_install")
class TestBankStatementImport(AccountTestInvoicingCommon):

    def _make_attachment(self, filename, content_bytes):
        return self.env["ir.attachment"].create(
            {
                "name": filename,
                "datas": base64.b64encode(content_bytes),
                "res_model": "account.journal",
                "res_id": self.company_data["default_journal_bank"].id,
            }
        )

    def test_import_generic_csv_and_deduplication(self):
        bank_journal = self.company_data["default_journal_bank"]
        csv_text = (
            "\ufeffDate,Label,Amount,Partner,Reference,Balance\n"
            "2025-05-01,Coffee Shop,-12.50,,POS001,987.50\n"
            "2025-05-01,Coffee Shop,-12.50,,POS001,975.00\n"
            f"2025-05-02,Customer Payment,500.00,{self.partner_a.name},INV001,1475.00\n"
        )
        att = self._make_attachment("generic_may.csv", csv_text.encode("utf-8"))

        res1 = bank_journal._import_bank_statement(att)
        self.assertEqual(res1["imported_count"], 3)
        self.assertEqual(res1["skipped_duplicates"], 0)
        self.assertEqual(len(res1["statement_ids"]), 1)

        stmt = self.env["account.bank.statement"].browse(res1["statement_ids"][0])
        self.assertAlmostEqual(stmt.balance_start, 1000.00, places=2)
        self.assertAlmostEqual(stmt.balance_end_real, 1475.00, places=2)

        lines = self.env["account.bank.statement.line"].browse(res1["line_ids"])
        partner_line = lines.filtered(lambda l: l.payment_ref == "Customer Payment")
        self.assertEqual(partner_line.partner_id, self.partner_a)

        # Re-importing the exact same file must skip all 3 lines cleanly
        att2 = self._make_attachment("generic_may_reimport.csv", csv_text.encode("utf-8"))
        res2 = bank_journal._import_bank_statement(att2)
        self.assertEqual(res2["imported_count"], 0)
        self.assertEqual(res2["skipped_duplicates"], 3)

    def test_import_dbs_singapore_csv(self):
        bank_journal = self.company_data["default_journal_bank"]
        dbs_csv = (
            "Account Details For:,DBS Autosave Account\n"
            "Account Number:,001-900123-4\n"
            "Currency:,SGD\n"
            "\n"
            "Transaction Date,Value Date,Statement Date,Reference,Debit Amount,Credit Amount,Balance,Transaction Ref1,Transaction Ref2\n"
            "15 May 2025,15 May 2025,15 May 2025,FAST001,,\"2,500.00\",\"12,500.00\",Client Receipt,INV-2025-01\n"
            "14 May 2025,14 May 2025,14 May 2025,GIRO002,350.25,,\"10,000.00\",AWS Cloud Bill,REF-AWS\n"
            "Total,,,,350.25,\"2,500.00\",,,\n"
        )
        att = self._make_attachment("dbs_may.csv", dbs_csv.encode("utf-8"))

        detected = bank_journal._detect_best_import_template("dbs_may.csv", dbs_csv.encode("utf-8"))
        self.assertEqual(detected.code, "SG_DBS")

        res = bank_journal._import_bank_statement(att)
        self.assertEqual(res["imported_count"], 2)
        lines = self.env["account.bank.statement.line"].browse(res["line_ids"]).sorted("date")
        self.assertEqual(lines[0].date, date(2025, 5, 14))
        self.assertAlmostEqual(lines[0].amount, -350.25, places=2)
        self.assertEqual(lines[0].payment_ref, "AWS Cloud Bill")
        self.assertEqual(lines[1].date, date(2025, 5, 15))
        self.assertAlmostEqual(lines[1].amount, 2500.00, places=2)

        stmt = self.env["account.bank.statement"].browse(res["statement_ids"][0])
        self.assertAlmostEqual(stmt.balance_end_real, 12500.00, places=2)
        self.assertAlmostEqual(stmt.balance_start, 10350.25, places=2)

    def test_import_ocbc_singapore_csv(self):
        bank_journal = self.company_data["default_journal_bank"]
        ocbc_csv = (
            "Account No,501-123456-001\n"
            "Available Balance,8800.00\n"
            "Transaction date,Value date,Description,Withdrawals (SGD),Deposits (SGD),Ledger Balance\n"
            "10/05/2025,10/05/2025,PAYNOW TRANSFER OUT,120.00,,8800.00\n"
            "09/05/2025,09/05/2025,FAST INWARD CREDIT,,920.00,8920.00\n"
        )
        att = self._make_attachment("ocbc_may.csv", ocbc_csv.encode("utf-8"))

        detected = bank_journal._detect_best_import_template("ocbc_may.csv", ocbc_csv.encode("utf-8"))
        self.assertEqual(detected.code, "SG_OCBC")

        res = bank_journal._import_bank_statement(att)
        self.assertEqual(res["imported_count"], 2)
        lines = self.env["account.bank.statement.line"].browse(res["line_ids"]).sorted("date")
        self.assertEqual(lines[0].date, date(2025, 5, 9))
        self.assertAlmostEqual(lines[0].amount, 920.00, places=2)
        self.assertEqual(lines[1].date, date(2025, 5, 10))
        self.assertAlmostEqual(lines[1].amount, -120.00, places=2)

    def test_import_uob_singapore_xlsx(self):
        if openpyxl is None:
            self.skipTest("openpyxl not installed")
        bank_journal = self.company_data["default_journal_bank"]
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["UOB Statement Export"])
        ws.append(["Account:", "301-888-999-0"])
        ws.append([])
        ws.append(["Transaction Date", "Transaction Description", "Withdrawal", "Deposit", "Available Balance", "Your Reference"])
        ws.append(["20 May 2025", "UOB PayNow In", None, 1500.50, 6500.50, "PN20250520"])
        ws.append(["19 May 2025", "Supplier Giro", 499.50, None, 5000.00, "GIRO99"])
        buf = io.BytesIO()
        wb.save(buf)
        xlsx_bytes = buf.getvalue()

        detected = bank_journal._detect_best_import_template("uob_may.xlsx", xlsx_bytes)
        self.assertEqual(detected.code, "SG_UOB")

        att = self._make_attachment("uob_may.xlsx", xlsx_bytes)
        res = bank_journal._import_bank_statement(att)
        self.assertEqual(res["imported_count"], 2)
        lines = self.env["account.bank.statement.line"].browse(res["line_ids"]).sorted("date")
        self.assertAlmostEqual(lines[0].amount, -499.50, places=2)
        self.assertAlmostEqual(lines[1].amount, 1500.50, places=2)

    def test_custom_mapping_and_save_template(self):
        bank_journal = self.company_data["default_journal_bank"]
        custom_csv = (
            "Posting;Narration;SignedAmt\n"
            "2025/05/21;Custom Bank Entry;321.45\n"
        )
        att = self._make_attachment("custom_semi.csv", custom_csv.encode("utf-8"))

        wizard = self.env["account.bank.statement.import"].create(
            {
                "journal_id": bank_journal.id,
                "attachment_ids": [Command.set([att.id])],
                "use_custom_mapping": True,
                "save_as_default_template": True,
                "custom_delimiter": ";",
                "custom_date_format": "%Y/%m/%d",
                "custom_amount_mode": "signed",
                "custom_date_column": "Posting",
                "custom_label_column": "Narration",
                "custom_amount_column": "SignedAmt",
                "save_new_template_name": "Maybank Custom Semi",
            }
        )
        self.assertEqual(wizard.preview_row_count, 1)
        self.assertIn("Custom Bank Entry", wizard.preview_html)

        wizard.import_file()
        saved_tmpl = self.env["account.bank.statement.import.template"].search(
            [("name", "=", "Maybank Custom Semi")], limit=1
        )
        self.assertTrue(saved_tmpl)
        self.assertEqual(bank_journal.statement_import_template_id, saved_tmpl)

    def test_journal_drag_drop_create_document_from_attachment(self):
        bank_journal = self.company_data["default_journal_bank"]
        csv_text = "Date,Label,Amount\n2025-05-22,Dropzone Line,88.00\n"
        att = self._make_attachment("drop_test.csv", csv_text.encode("utf-8"))
        action = bank_journal.create_document_from_attachment(att.ids)
        self.assertEqual(action.get("type"), "ir.actions.client")
        self.assertEqual(action.get("tag"), "ansis_bank_reconciliation")
        line = self.env["account.bank.statement.line"].search(
            [("journal_id", "=", bank_journal.id), ("payment_ref", "=", "Dropzone Line")],
            limit=1,
        )
        self.assertTrue(line)
        self.assertAlmostEqual(line.amount, 88.00, places=2)

    def test_unsupported_format_raises_user_error(self):
        bank_journal = self.company_data["default_journal_bank"]
        att = self._make_attachment("statement.pdf", b"%PDF-1.4 fake pdf")
        with self.assertRaises(UserError):
            bank_journal._import_bank_statement(att)
