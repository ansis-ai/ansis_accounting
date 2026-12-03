# -*- coding: utf-8 -*-
{
    "name": "ANSIS Accounting Reports",
    "version": "18.0.1.0.0",
    "category": "Accounting/Accounting",
    "sequence": 31,
    "summary": "Clean-room Financial Reports Engine for Odoo 18 Community",
    "description": """
Clean-room LGPL-3 replacement for Odoo Enterprise account_reports:
- Native 6-engine account.report evaluator (domain, tax_tags, account_codes, aggregation, external, custom)
- OWL interactive AccountReportViewer with comparisons, growth %, analytic filters, drill-down, annotations
- Balance Sheet, P&L, Cash Flow, General Ledger, Trial Balance, Partner Ledger, Aged AR/AP, Generic Tax & Closing Wizard
- Bank Reconciliation Report, Executive Summary, Journal Audit, Multicurrency Revaluation, Deferrals & Scheduled Send
- PDF and native XLSX exports
    """,
    "author": "ANSIS Pte Ltd",
    "website": "https://ansis.com.sg",
    "license": "LGPL-3",
    "depends": [
        "account",
        "mail",
    ],
    "excludes": [
        "account_reports",
        "dynamic_accounts_report",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/report_schedule_data.xml",
        "data/reports/balance_sheet.xml",
        "data/reports/profit_and_loss.xml",
        "data/reports/core_dynamic_reports.xml",
        "data/reports/extended_reports.xml",
        "views/report_pdf_template.xml",
        "views/account_report_views.xml",
        "views/account_report_budget_views.xml",
        "views/account_report_schedule_views.xml",
        "views/account_move_deferred_views.xml",
        "views/res_config_settings_views.xml",
        "wizard/account_tax_closing_wizard_views.xml",
        "wizard/account_multicurrency_revaluation_wizard_views.xml",
        "views/account_report_menuitems.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "ansis_account_reports/static/src/components/account_report/account_report.scss",
            "ansis_account_reports/static/src/components/account_report/account_report.js",
            "ansis_account_reports/static/src/components/account_report/account_report.xml",
        ],
    },
    "installable": True,
    "application": False,
}
