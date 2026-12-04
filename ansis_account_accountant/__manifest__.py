# -*- coding: utf-8 -*-
{
    "name": "ANSIS Accounting Core & Bank Reconciliation",
    "version": "18.0.1.0.0",
    "category": "Accounting/Accounting",
    "sequence": 30,
    "summary": "Clean-room Core Accounting Controls & Interactive Bank Reconciliation for Odoo 18 Community",
    "description": """
Clean-room LGPL-3 replacement for Enterprise account_accountant:
- Fiscal years (account.fiscal.year), lock dates & lock exceptions
- Invoicing switch threshold & Anglo-Saxon settings
- Reconcile & Auto-Reconcile wizards
- OWL 2.0 split-pane Bank Reconciliation Workspace & reconcile model engine
- Accounting digest KPI (kpi_account_bank_cash)
    """,
    "author": "ANSIS Pte Ltd",
    "website": "https://ansis.com.sg",
    "license": "LGPL-3",
    "depends": [
        "account",
        "mail",
        "digest",
        "web_tour",
        "ansis_account_reports",
    ],
    "excludes": [
        "account_accountant",
        "base_accounting_kit",
    ],
    "data": [
        "security/account_accountant_security.xml",
        "security/ir.model.access.csv",
        "data/digest_data.xml",
        "views/account_fiscal_year_views.xml",
        "views/account_lock_exception_views.xml",
        "wizard/account_change_lock_date_views.xml",
        "wizard/account_reconcile_wizard_views.xml",
        "wizard/account_auto_reconcile_wizard_views.xml",
        "views/account_move_views.xml",
        "views/account_journal_dashboard_views.xml",
        "views/bank_rec_views.xml",
        "views/account_bank_statement_views.xml",
        "views/res_config_settings_views.xml",
        "views/digest_views.xml",
        "views/account_menuitems.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "ansis_account_accountant/static/src/components/bank_reconciliation/bank_reconciliation.scss",
            "ansis_account_accountant/static/src/components/bank_reconciliation/bank_reconciliation.js",
            "ansis_account_accountant/static/src/components/bank_reconciliation/bank_reconciliation.xml",
        ],
    },
    "installable": True,
    "application": False,
}
