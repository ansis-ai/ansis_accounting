# -*- coding: utf-8 -*-
from datetime import date

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.exceptions import ValidationError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestFiscalYear(AccountTestInvoicingCommon):

    def test_fiscal_year_constraints_and_dates(self):
        company = self.company_data["company"]
        company.write({"fiscalyear_last_day": 31, "fiscalyear_last_month": "12"})

        with self.assertRaises(ValidationError):
            self.env["account.fiscal.year"].create(
                {
                    "name": "Invalid FY",
                    "date_from": date(2025, 12, 31),
                    "date_to": date(2025, 1, 1),
                    "company_id": company.id,
                }
            )

        fy_short = self.env["account.fiscal.year"].create(
            {
                "name": "Short FY 2025",
                "date_from": date(2025, 1, 1),
                "date_to": date(2025, 5, 31),
                "company_id": company.id,
            }
        )

        # Overlapping fiscal year on same company must fail
        with self.assertRaises(ValidationError):
            self.env["account.fiscal.year"].create(
                {
                    "name": "Overlapping FY",
                    "date_from": date(2025, 5, 15),
                    "date_to": date(2025, 12, 31),
                    "company_id": company.id,
                }
            )

        # Date inside custom FY returns the custom FY range and record
        res_inside = company.compute_fiscalyear_dates(date(2025, 3, 15))
        self.assertEqual(res_inside["date_from"], date(2025, 1, 1))
        self.assertEqual(res_inside["date_to"], date(2025, 5, 31))
        self.assertEqual(res_inside.get("record"), fy_short)

        # Date after custom FY in same calendar year clamps start date to avoid overlap
        res_after = company.compute_fiscalyear_dates(date(2025, 8, 1))
        self.assertEqual(res_after["date_from"], date(2025, 6, 1))
        self.assertEqual(res_after["date_to"], date(2025, 12, 31))
        self.assertFalse(res_after.get("record"))

        # Custom FY starting later in the year clamps end date of earlier fallback range
        self.env["account.fiscal.year"].create(
            {
                "name": "Late FY 2026",
                "date_from": date(2026, 7, 1),
                "date_to": date(2026, 12, 31),
                "company_id": company.id,
            }
        )
        res_before = company.compute_fiscalyear_dates(date(2026, 2, 1))
        self.assertEqual(res_before["date_from"], date(2026, 1, 1))
        self.assertEqual(res_before["date_to"], date(2026, 6, 30))
