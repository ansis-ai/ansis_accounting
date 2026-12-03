# -*- coding: utf-8 -*-
from datetime import date

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestLockDateWizard(AccountTestInvoicingCommon):

    def test_lock_date_wizard_update_and_exception(self):
        company = self.company_data["company"]
        wizard = (
            self.env["account.change.lock.date"]
            .with_company(company)
            .create(
                {
                    "company_id": company.id,
                    "fiscalyear_lock_date": date(2025, 1, 31),
                    "sale_lock_date": date(2025, 2, 28),
                    "purchase_lock_date": date(2025, 2, 15),
                    "tax_lock_date": date(2025, 1, 31),
                }
            )
        )
        wizard.change_lock_date()

        self.assertEqual(company.fiscalyear_lock_date, date(2025, 1, 31))
        self.assertEqual(company.sale_lock_date, date(2025, 2, 28))
        self.assertEqual(company.purchase_lock_date, date(2025, 2, 15))
        self.assertEqual(company.tax_lock_date, date(2025, 1, 31))
        self.assertFalse(company.hard_lock_date)

        # Updating again without changing hard_lock_date must not fail
        wizard2 = (
            self.env["account.change.lock.date"]
            .with_company(company)
            .create(
                {
                    "company_id": company.id,
                    "create_exception": True,
                    "exception_lock_date_field": "fiscalyear_lock_date",
                    "exception_lock_date": date(2024, 12, 31),
                    "exception_user_id": self.env.user.id,
                    "exception_duration": "4h",
                    "exception_reason": "Year-end adjustment",
                }
            )
        )
        wizard2.change_lock_date()

        exception = self.env["account.lock_exception"].search(
            [("company_id", "=", company.id), ("reason", "=", "Year-end adjustment")],
            limit=1,
        )
        self.assertTrue(exception)
        self.assertEqual(exception.state, "active")
        self.assertEqual(company.user_fiscalyear_lock_date, date(2024, 12, 31))

    def test_lock_date_wizard_requires_manager(self):
        company = self.company_data["company"]
        non_manager = self.env["res.users"].create(
            {
                "name": "Regular Accountant",
                "login": "regular_accountant_lock_test",
                "email": "regular@example.com",
                "company_id": company.id,
                "company_ids": [(6, 0, [company.id])],
                "groups_id": [(6, 0, [self.env.ref("account.group_account_user").id])],
            }
        )
        wizard = (
            self.env["account.change.lock.date"]
            .with_user(non_manager)
            .with_company(company)
            .sudo()
            .create({"company_id": company.id, "sale_lock_date": date(2025, 3, 1)})
        )
        with self.assertRaises(UserError):
            wizard.with_user(non_manager).change_lock_date()
