# -*- coding: utf-8 -*-
import base64
from datetime import date

from psycopg2 import IntegrityError

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestBankStatementImportBase(AccountTestInvoicingCommon):
    def test_unique_import_id_sql_constraint_and_available_sources(self):
        journal = self.company_data["default_journal_bank"]
        sources = dict(journal._get_bank_statements_available_sources())
        self.assertIn("file_import", sources)

        StatementLine = self.env["account.bank.statement.line"]
        StatementLine.create(
            {
                "journal_id": journal.id,
                "date": date(2025, 5, 1),
                "payment_ref": "Unique Test Tx",
                "amount": 100.0,
                "unique_import_id": f"{journal.id}-hash-001",
            }
        )
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            StatementLine.create(
                {
                    "journal_id": journal.id,
                    "date": date(2025, 5, 1),
                    "payment_ref": "Duplicate Hash Tx",
                    "amount": 100.0,
                    "unique_import_id": f"{journal.id}-hash-001",
                }
            )

    def test_unsupported_format_raises_user_error(self):
        journal = self.company_data["default_journal_bank"]
        att = self.env["ir.attachment"].create(
            {
                "name": "statement.pdf",
                "datas": base64.b64encode(b"%PDF-1.4 fake"),
                "res_model": "account.journal",
                "res_id": journal.id,
            }
        )
        with self.assertRaises(UserError):
            journal._import_bank_statement(att)
