# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestUmbrellaSuite(TransactionCase):
    def test_all_mirrored_ansis_modules_installed(self):
        expected = {
            "ansis_accountant",
            "ansis_account_accountant",
            "ansis_account_reports",
            "ansis_account_followup",
            "ansis_account_bank_statement_import",
            "ansis_account_bank_statement_import_csv",
        }
        mods = self.env["ir.module.module"].search([("name", "in", list(expected))])
        states = {m.name: m.state for m in mods}
        for mod_name in expected:
            self.assertEqual(states.get(mod_name), "installed")

        finance_menu = self.env.ref("account.menu_finance")
        self.assertEqual(finance_menu.name, "Accounting")
