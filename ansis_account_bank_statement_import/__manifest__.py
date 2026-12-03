# -*- coding: utf-8 -*-
{
    "name": "ANSIS Bank Statement Import (Base)",
    "version": "18.0.1.0.0",
    "category": "Accounting/Accounting",
    "sequence": 32,
    "summary": "Clean-room Bank Statement Import Framework for Odoo 18 Community",
    "description": """
Clean-room LGPL-3 replacement for Enterprise account_bank_statement_import:
- Pluggable journal _parse_file() framework for downstream format modules (CSV/XLSX, OFX, QIF, CAMT)
- SHA-256 unique_import_id deduplication constraint on account.bank.statement.line
- Dashboard Import button and drag-and-drop attachment import handler
- Base account.bank.statement.import wizard
    """,
    "author": "ANSIS Pte Ltd",
    "website": "https://ansis.com.sg",
    "license": "LGPL-3",
    "depends": [
        "account",
    ],
    "excludes": [
        "account_bank_statement_import",
    ],
    "data": [
        "security/ir.model.access.csv",
        "wizard/account_bank_statement_import_views.xml",
        "views/account_journal_dashboard_views.xml",
    ],
    "installable": True,
    "application": False,
}
