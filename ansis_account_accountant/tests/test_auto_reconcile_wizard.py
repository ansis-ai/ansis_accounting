# -*- coding: utf-8 -*-
from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestAutoReconcileWizard(AccountTestInvoicingCommon):

    def _create_receivable_line(self, amount, partner, entry_date="2025-04-01"):
        account = self.company_data["default_account_receivable"]
        counterpart = self.company_data["default_account_revenue"]
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": entry_date,
                "journal_id": self.company_data["default_journal_misc"].id,
                "line_ids": [
                    Command.create(
                        {
                            "name": f"Line {amount}",
                            "account_id": account.id,
                            "partner_id": partner.id,
                            "debit": amount if amount > 0 else 0.0,
                            "credit": -amount if amount < 0 else 0.0,
                        }
                    ),
                    Command.create(
                        {
                            "name": "Counterpart",
                            "account_id": counterpart.id,
                            "partner_id": partner.id,
                            "debit": -amount if amount < 0 else 0.0,
                            "credit": amount if amount > 0 else 0.0,
                        }
                    ),
                ],
            }
        )
        move.action_post()
        return move.line_ids.filtered(lambda l: l.account_id == account)

    def test_auto_reconcile_one_to_one(self):
        l1 = self._create_receivable_line(120.0, self.partner_a)
        l2 = self._create_receivable_line(-120.0, self.partner_a)
        l3 = self._create_receivable_line(75.0, self.partner_b)
        l4 = self._create_receivable_line(-75.0, self.partner_a)  # different partner -> must not match l3

        wizard = self.env["account.auto.reconcile.wizard"].create(
            {
                "company_id": self.company_data["company"].id,
                "search_mode": "one_to_one",
            }
        )
        wizard.auto_reconcile()

        self.assertTrue(l1.reconciled)
        self.assertTrue(l2.reconciled)
        self.assertFalse(l3.reconciled)
        self.assertFalse(l4.reconciled)

    def test_auto_reconcile_zero_balance_group(self):
        inv1 = self._create_receivable_line(60.0, self.partner_a, "2025-04-02")
        inv2 = self._create_receivable_line(40.0, self.partner_a, "2025-04-03")
        pay = self._create_receivable_line(-100.0, self.partner_a, "2025-04-04")

        wizard = self.env["account.auto.reconcile.wizard"].create(
            {
                "company_id": self.company_data["company"].id,
                "partner_ids": [Command.set([self.partner_a.id])],
                "search_mode": "zero_balance",
            }
        )
        wizard.auto_reconcile()

        self.assertTrue(inv1.reconciled)
        self.assertTrue(inv2.reconciled)
        self.assertTrue(pay.reconciled)
