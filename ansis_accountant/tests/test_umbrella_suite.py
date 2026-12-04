# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged

from ..hooks import sync_accounting_menu_translations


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

        # Simulate another active English locale still carrying "Invoicing" and verify sync updates it
        lang_gb = self.env["res.lang"].with_context(active_test=False).search([("code", "=", "en_GB")], limit=1)
        if lang_gb:
            lang_gb.write({"active": True})
            finance_menu.with_context(lang="en_GB").write({"name": "Invoicing"})
            sync_accounting_menu_translations(self.env, uninstall=False)
            self.assertEqual(finance_menu.with_context(lang="en_GB").name, "Accounting")
