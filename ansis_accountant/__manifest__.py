# -*- coding: utf-8 -*-
# Part of ANSIS Accounting. See LICENSE file for full copyright and licensing details.
{
    "name": "ANSIS Accounting",
    "version": "18.0.1.0.0",
    "category": "Accounting/Accounting",
    "sequence": 30,
    "summary": "Clean-room Enterprise Accounting Suite Umbrella App for Odoo 18 Community",
    "description": """
ANSIS Accounting Suite (Odoo 18 Community, LGPL-3)
==================================================
Clean-room 1:1 replacement for Odoo 18 Enterprise accounting modules:
- ansis_account_accountant (replaces account_accountant)
- ansis_account_reports (replaces account_reports)
- ansis_account_followup (replaces account_followup)
- ansis_account_bank_statement_import (replaces account_bank_statement_import)
- ansis_account_bank_statement_import_csv (replaces account_bank_statement_import_csv)
- ansis_l10n_sg_reports (auto-installed with l10n_sg; replaces l10n_sg_reports)
    """,
    "author": "ANSIS Pte Ltd",
    "website": "https://ansis.com.sg",
    "license": "LGPL-3",
    "depends": [
        "ansis_account_accountant",
        "ansis_account_reports",
        "ansis_account_followup",
        "ansis_account_bank_statement_import_csv",
    ],
    "excludes": [
        "accountant",
        "account_accountant",
        "account_reports",
        "account_bank_statement_import",
        "account_bank_statement_import_csv",
        "account_followup",
        "base_accounting_kit",
        "dynamic_accounts_report",
    ],
    "data": [
        "views/account_menuitems.xml",
    ],
    "installable": True,
    "application": True,
    "post_init_hook": "post_init_hook",
    "uninstall_hook": "uninstall_hook",
}
