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
        inv_line = invoice.line_ids.filtered(lambda l: l.account_id == self.company_data["default_account_receivable"])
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

        bulk_res = service.bulk_apply_model_and_validate([created1["id"], created2["id"]], model.id)
        self.assertEqual(set(bulk_res["validated_ids"]), {created1["id"], created2["id"]})

        ws = service.get_workspace_data(journal.id, filters={"status": "reconciled"})
        self.assertGreaterEqual(ws["total_count"], 2)

        action = journal.action_open_reconcile()
        self.assertEqual(action["type"], "ir.actions.client")
        self.assertEqual(action["tag"], "ansis_bank_reconciliation")

    def test_line_detail_returns_real_gl_and_suspense_accounts(self):
        journal = self.company_data["default_journal_bank"]
        st_line = self._create_st_line(125.0, payment_ref="Customer Receipt")
        detail = self.env["ansis.bank.rec.service"].get_line_detail(st_line.id)
        self.assertEqual(detail["liquidity_account_id"], journal.default_account_id.id)
        self.assertEqual(detail["liquidity_account_name"], journal.default_account_id.display_name)
        self.assertEqual(detail["suspense_account_id"], journal.suspense_account_id.id)
        self.assertEqual(detail["suspense_account_name"], journal.suspense_account_id.display_name)

    def test_paginated_smart_matching_prioritizes_payments_and_excludes_suspense(self):
        journal = self.company_data["default_journal_bank"]
        service = self.env["ansis.bank.rec.service"]

        # Create another unreconciled bank statement line (must NOT appear as a match candidate)
        other_st_line = self._create_st_line(201.65, payment_ref="Other Unreconciled Bank Line")

        # Create an open customer invoice & a posted customer payment on Outstanding Receipts
        invoice = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 5, 1),
            amounts=[201.65],
            taxes=[],
            post=True,
        )
        inv_num_spaced = invoice.name.replace("/", " ")
        payment = self.env["account.payment"].create(
            {
                "amount": 201.65,
                "payment_type": "inbound",
                "partner_type": "customer",
                "partner_id": self.partner_a.id,
                "journal_id": journal.id,
                "date": date(2025, 5, 2),
                "memo": invoice.name,
            }
        )
        payment.action_post()

        target_st = self._create_st_line(
            201.65,
            payment_ref=f"{inv_num_spaced} {self.partner_a.name.upper()} SGD 201.65",
        )
        detail = service.get_line_detail(target_st.id)
        candidates = detail["match_candidates"]
        candidate_aml_ids = {c["aml_id"] for c in candidates}

        # Exclude other bank statement suspense lines
        other_susp_ids = set(other_st_line._seek_for_lines()[1].ids)
        self.assertFalse(candidate_aml_ids & other_susp_ids)

        # Smart matching prefers Partner Payment (Outstanding Receipts) first when available
        self.assertTrue(candidates)
        self.assertEqual(candidates[0]["match_kind"], "payment")
        self.assertTrue(candidates[0]["exact_amount_match"])
        self.assertTrue(detail["line"]["suggestion"])
        self.assertEqual(detail["line"]["suggestion"]["rule_type"], "smart_match")
        self.assertIn("Payment", detail["line"]["suggestion"]["model_name"])

        # Default page size is 20; pagination & payment filter mode work as expected
        self.assertEqual(detail["match_candidates_limit"], 20)
        page = service.search_match_entries_paginated(target_st.id, filter_mode="payment", offset=0)
        self.assertEqual(page["limit"], 20)
        self.assertGreaterEqual(page["total_count"], 1)
        self.assertTrue(all(item["match_kind"] == "payment" for item in page["items"]))
        single_page = service.search_match_entries_paginated(target_st.id, filter_mode="payment", limit=1, offset=0)
        self.assertEqual(single_page["limit"], 1)
        self.assertEqual(len(single_page["items"]), 1)

    def test_bank_statement_drilldown_and_line_list_actions(self):
        journal = self.company_data["default_journal_bank"]
        stmt = self.env["account.bank.statement"].create(
            {
                "name": "DBS NOV 2026",
                "journal_id": journal.id,
                "date": date(2025, 5, 10),
            }
        )
        st_line = self.env["account.bank.statement.line"].create(
            {
                "journal_id": journal.id,
                "statement_id": stmt.id,
                "date": date(2025, 5, 10),
                "payment_ref": "Customer Giro Receipt",
                "amount": 150.0,
            }
        )

        journal_action = journal.open_action()
        self.assertEqual(journal_action["type"], "ir.actions.act_window")
        self.assertEqual(journal_action["res_model"], "account.bank.statement.line")
        self.assertEqual(journal_action["context"]["default_journal_id"], journal.id)

        stmt_lines_action = stmt.action_open_statement_lines()
        self.assertEqual(stmt_lines_action["res_model"], "account.bank.statement.line")
        self.assertIn(("statement_id", "=", stmt.id), stmt_lines_action["domain"])

        stmt_form_action = stmt.action_open_statement_form()
        self.assertEqual(stmt_form_action["res_model"], "account.bank.statement")
        self.assertEqual(stmt_form_action["res_id"], stmt.id)

        line_rec_action = st_line.action_open_reconcile_line()
        self.assertEqual(line_rec_action["type"], "ir.actions.client")
        self.assertEqual(line_rec_action["tag"], "ansis_bank_reconciliation")
        self.assertEqual(line_rec_action["params"]["st_line_id"], st_line.id)
        self.assertEqual(line_rec_action["params"]["status"], "unreconciled")

        empty_line_model = self.env["account.bank.statement.line"].with_context(default_journal_id=journal.id)
        ws_action = empty_line_model.action_open_reconciliation_workspace()
        self.assertEqual(ws_action["type"], "ir.actions.client")
        self.assertEqual(ws_action["tag"], "ansis_bank_reconciliation")
        self.assertEqual(ws_action["params"]["journal_id"], journal.id)

        ws_data = self.env["ansis.bank.rec.service"].get_workspace_data(
            journal.id,
            filters={"statement_id": stmt.id, "focus_line_id": st_line.id},
        )
        self.assertEqual(ws_data["journal"]["active_statement_name"], stmt.name)
        self.assertIn(st_line.id, [line["id"] for line in ws_data["lines"]])
