# -*- coding: utf-8 -*-
from datetime import date

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestBankReconciliation(AccountTestInvoicingCommon):

    def _create_st_line(self, amount, payment_ref="Bank Tx", partner=None, tx_date=None):
        return self.env["account.bank.statement.line"].create(
            {
                "journal_id": self.company_data["default_journal_bank"].id,
                "date": tx_date or date(2025, 5, 10),
                "payment_ref": payment_ref,
                "amount": amount,
                "partner_id": partner.id if partner else False,
            }
        )

    def test_reconcile_statement_line_against_invoice_and_reset(self):
        invoice = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 5, 1),
            amounts=[250.0],
            taxes=[],
            post=True,
        )
        inv_line = invoice.line_ids.filtered(
            lambda l: l.account_id == self.company_data["default_account_receivable"]
        )
        st_line = self._create_st_line(
            250.0,
            payment_ref=f"Payment {invoice.name}",
            partner=self.partner_a,
        )
        self.assertFalse(st_line.is_reconciled)

        service = self.env["ansis.bank.rec.service"]
        candidates = service.search_match_entries(st_line.id, query=invoice.name)
        match = next((c for c in candidates if c["aml_id"] == inv_line.id), None)
        self.assertTrue(match)

        detail = service.validate_reconciliation(
            st_line.id,
            [
                {
                    "aml_id": inv_line.id,
                    "balance": match["suggested_counterpart_balance"],
                    "name": match["name"],
                }
            ],
            partner_id=self.partner_a.id,
        )
        self.assertTrue(detail["line"]["is_reconciled"])
        self.assertTrue(st_line.is_reconciled)
        self.assertEqual(invoice.payment_state, "paid")
        self.assertTrue(inv_line.reconciled)

        # Reset must undo reconciliation and restore suspense line
        reset_detail = service.reset_reconciliation(st_line.id)
        self.assertFalse(reset_detail["line"]["is_reconciled"])
        self.assertFalse(inv_line.reconciled)

    def test_reconcile_manual_operation_with_tax(self):
        st_line = self._create_st_line(-115.0, payment_ref="Office Supplies")
        service = self.env["ansis.bank.rec.service"]
        expense_acc = self.company_data["default_account_expense"]

        # Unbalanced counterpart must raise UserError
        with self.assertRaises(UserError):
            service.validate_reconciliation(
                st_line.id,
                [{"account_id": expense_acc.id, "balance": 50.0, "name": "Short"}],
            )

        detail = service.validate_reconciliation(
            st_line.id,
            [
                {
                    "account_id": expense_acc.id,
                    "balance": 115.0,
                    "name": "Stationery",
                    "tax_ids": [self.tax_purchase_a.id],
                }
            ],
        )
        self.assertTrue(detail["line"]["is_reconciled"])
        self.assertTrue(any(l.tax_line_id for l in st_line.move_id.line_ids))

    def test_reconcile_model_writeoff_suggestion_and_button(self):
        expense_acc = self.company_data["default_account_expense"]
        model_btn = self.env["account.reconcile.model"].create(
            {
                "name": "Bank Fees",
                "rule_type": "writeoff_button",
                "company_id": self.company_data["company"].id,
                "line_ids": [
                    Command.create(
                        {
                            "account_id": expense_acc.id,
                            "label": "Monthly Bank Fee",
                            "amount_type": "percentage",
                            "amount_string": "100",
                        }
                    )
                ],
            }
        )
        model_sugg = self.env["account.reconcile.model"].create(
            {
                "name": "Auto Bank Charges",
                "rule_type": "writeoff_suggestion",
                "company_id": self.company_data["company"].id,
                "match_nature": "amount_paid",
                "match_label": "contains",
                "match_label_param": "BANK FEE",
                "line_ids": [
                    Command.create(
                        {
                            "account_id": expense_acc.id,
                            "label": "Bank Charges",
                            "amount_type": "percentage",
                            "amount_string": "100",
                        }
                    )
                ],
            }
        )

        st_line = self._create_st_line(-15.0, payment_ref="DBS BANK FEE")
        service = self.env["ansis.bank.rec.service"]
        detail = service.get_line_detail(st_line.id)
        self.assertTrue(detail["line"]["suggestion"])
        self.assertEqual(detail["line"]["suggestion"]["model_id"], model_sugg.id)

        applied = service.apply_reconcile_model(st_line.id, model_btn.id)
        self.assertTrue(applied["matched"])
        self.assertAlmostEqual(applied["lines"][0]["balance"], 15.0, places=2)

    def test_reconcile_model_invoice_matching_with_tolerance(self):
        invoice = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 5, 2),
            amounts=[100.0],
            taxes=[],
            post=True,
        )
        expense_acc = self.company_data["default_account_expense"]
        self.env["account.reconcile.model"].create(
            {
                "name": "Customer Invoice Match w/ 5% Tolerance",
                "rule_type": "invoice_matching",
                "company_id": self.company_data["company"].id,
                "auto_reconcile": True,
                "allow_payment_tolerance": True,
                "payment_tolerance_type": "percentage",
                "payment_tolerance_param": 5.0,
                "line_ids": [
                    Command.create(
                        {
                            "account_id": expense_acc.id,
                            "label": "Payment Tolerance",
                            "amount_type": "percentage",
                            "amount_string": "100",
                        }
                    )
                ],
            }
        )
        # Customer paid 97.00 instead of 100.00 (3% short -> within 5% tolerance)
        st_line = self._create_st_line(
            97.0,
            payment_ref=f"Receipt {invoice.name}",
            partner=self.partner_a,
        )
        service = self.env["ansis.bank.rec.service"]
        res = service.bulk_auto_validate_suggestions(
            self.company_data["default_journal_bank"].id,
            st_line_ids=[st_line.id],
            only_auto=True,
        )
        self.assertIn(st_line.id, res["validated_ids"])
        self.assertTrue(st_line.is_reconciled)

    def test_bulk_apply_model_and_workspace_rpc(self):
        expense_acc = self.company_data["default_account_expense"]
        model = self.env["account.reconcile.model"].create(
            {
                "name": "Bulk Fee Model",
                "rule_type": "writeoff_button",
                "company_id": self.company_data["company"].id,
                "line_ids": [
                    Command.create(
                        {
                            "account_id": expense_acc.id,
                            "label": "Bulk Fee",
                            "amount_type": "percentage",
                            "amount_string": "100",
                        }
                    )
                ],
            }
        )
        journal = self.company_data["default_journal_bank"]
        service = self.env["ansis.bank.rec.service"]

        created1 = service.create_statement_line(
            journal.id, {"date": "2025-05-11", "payment_ref": "Fee 1", "amount": -5.0}
        )
        created2 = service.create_statement_line(
            journal.id, {"date": "2025-05-12", "payment_ref": "Fee 2", "amount": -7.0}
        )

        # Chatter & To Check toggle
        msgs = service.post_chatter_note(created1["id"], "Verified bank fee receipt")
        self.assertTrue(any("Verified bank fee receipt" in m["body"] for m in msgs))
        toggled = service.toggle_to_check(created1["id"])
        self.assertFalse(toggled["checked"])

        bulk_res = service.bulk_apply_model_and_validate(
            [created1["id"], created2["id"]], model.id
        )
        self.assertEqual(set(bulk_res["validated_ids"]), {created1["id"], created2["id"]})

        ws = service.get_workspace_data(journal.id, filters={"status": "reconciled"})
        self.assertGreaterEqual(ws["total_count"], 2)

        action = journal.action_open_reconcile()
        self.assertEqual(action["type"], "ir.actions.client")
        self.assertEqual(action["tag"], "ansis_bank_reconciliation")
