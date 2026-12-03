# -*- coding: utf-8 -*-
import base64
from datetime import date

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestPredictionAndPreview(AccountTestInvoicingCommon):
    def test_vendor_bill_account_prediction(self):
        special_exp = self.env["account.account"].create(
            {
                "name": "Cloud Infrastructure Expense",
                "code": "659950",
                "account_type": "expense",
            }
        )
        hist_bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.partner_b.id,
                "invoice_date": date(2025, 4, 1),
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Cloud Hosting AWS Production",
                            "account_id": special_exp.id,
                            "quantity": 1,
                            "price_unit": 320.0,
                        }
                    )
                ],
            }
        )
        hist_bill.action_post()

        draft_bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.partner_b.id,
                "invoice_date": date(2025, 5, 1),
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Cloud Hosting AWS May",
                            "account_id": self.company_data["default_account_expense"].id,
                            "quantity": 1,
                            "price_unit": 350.0,
                        }
                    )
                ],
            }
        )
        updated = draft_bill.action_predict_accounts()
        self.assertEqual(updated, 1)
        self.assertEqual(draft_bill.invoice_line_ids[0].account_id, special_exp)

    def test_bank_rec_pdf_preview_attachments(self):
        journal = self.company_data["default_journal_bank"]
        att = self.env["ir.attachment"].create(
            {
                "name": "May_Statement.pdf",
                "datas": base64.b64encode(b"%PDF-1.4\n%fake\n"),
                "mimetype": "application/pdf",
            }
        )
        stmt = self.env["account.bank.statement"].create(
            {
                "name": "May 2025 Statement",
                "journal_id": journal.id,
                "date": date(2025, 5, 31),
                "attachment_ids": [Command.link(att.id)],
            }
        )
        st_line = self.env["account.bank.statement.line"].create(
            {
                "journal_id": journal.id,
                "statement_id": stmt.id,
                "date": date(2025, 5, 20),
                "payment_ref": "Bank Fee",
                "amount": -25.0,
            }
        )
        detail = self.env["ansis.bank.rec.service"].get_line_detail(st_line.id)
        self.assertEqual(len(detail["attachments"]), 1)
        self.assertTrue(detail["attachments"][0]["is_pdf"])
        self.assertEqual(detail["attachments"][0]["url"], f"/web/content/{att.id}")
