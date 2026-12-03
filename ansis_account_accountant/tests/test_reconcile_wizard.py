# -*- coding: utf-8 -*-
from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestReconcileWizard(AccountTestInvoicingCommon):

    def _create_receivable_entry(self, amount, partner=None, post=True, account=None):
        partner = partner or self.partner_a
        account = account or self.company_data["default_account_receivable"]
        counterpart = self.company_data["default_account_revenue"]
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": "2025-03-01",
                "journal_id": self.company_data["default_journal_misc"].id,
                "line_ids": [
                    Command.create(
                        {
                            "name": "Receivable line",
                            "account_id": account.id,
                            "partner_id": partner.id,
                            "debit": amount if amount > 0 else 0.0,
                            "credit": -amount if amount < 0 else 0.0,
                        }
                    ),
                    Command.create(
                        {
                            "name": "Counterpart line",
                            "account_id": counterpart.id,
                            "partner_id": partner.id,
                            "debit": -amount if amount < 0 else 0.0,
                            "credit": amount if amount > 0 else 0.0,
                        }
                    ),
                ],
            }
        )
        if post:
            move.action_post()
        return move.line_ids.filtered(lambda l: l.account_id == account)

    def test_balanced_reconcile(self):
        line_pos = self._create_receivable_entry(100.0)
        line_neg = self._create_receivable_entry(-100.0)

        wizard = self.env["account.reconcile.wizard"].create(
            {"move_line_ids": [Command.set((line_pos + line_neg).ids)]}
        )
        self.assertFalse(wizard.is_write_off_required)
        wizard.reconcile()

        self.assertTrue(line_pos.reconciled)
        self.assertTrue(line_neg.reconciled)

    def test_unbalanced_reconcile_with_writeoff_and_tax(self):
        line_pos = self._create_receivable_entry(100.0)
        line_neg = self._create_receivable_entry(-90.0)
        writeoff_account = self.company_data["default_account_expense"]

        wizard = self.env["account.reconcile.wizard"].create(
            {
                "move_line_ids": [Command.set((line_pos + line_neg).ids)],
                "account_id": writeoff_account.id,
                "tax_id": self.tax_sale_a.id,
                "label": "Small balance write-off",
            }
        )
        self.assertTrue(wizard.is_write_off_required)
        self.assertTrue(wizard.allow_partials)
        wizard.reconcile()

        self.assertTrue(line_pos.reconciled)
        self.assertTrue(line_neg.reconciled)
        self.assertEqual(line_pos.amount_residual, 0.0)
        self.assertEqual(line_neg.amount_residual, 0.0)

    def test_partial_reconcile_open(self):
        line_pos = self._create_receivable_entry(100.0)
        line_neg = self._create_receivable_entry(-60.0)

        wizard = self.env["account.reconcile.wizard"].create(
            {"move_line_ids": [Command.set((line_pos + line_neg).ids)]}
        )
        self.assertTrue(wizard.allow_partials)
        wizard.reconcile_open()

        self.assertTrue(line_neg.reconciled)
        self.assertFalse(line_pos.reconciled)
        self.assertEqual(line_pos.amount_residual, 40.0)

    def test_validation_rejects_draft_or_non_reconcilable(self):
        draft_line = self._create_receivable_entry(50.0, post=False)
        with self.assertRaises(UserError):
            draft_line.action_reconcile()
            self.env["account.reconcile.wizard"].create(
                {"move_line_ids": [Command.set(draft_line.ids)]}
            ).reconcile()

        non_rec_acc = self.company_data["default_account_revenue"]
        non_rec_line = self._create_receivable_entry(50.0, account=non_rec_acc)
        with self.assertRaises(UserError):
            self.env["account.reconcile.wizard"].create(
                {"move_line_ids": [Command.set(non_rec_line.ids)]}
            ).reconcile()
