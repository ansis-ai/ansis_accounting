# -*- coding: utf-8 -*-
{
    "name": "Singapore - Accounting Reports (ANSIS)",
    "version": "18.0.1.0.0",
    "category": "Accounting/Localizations/Reporting",
    "summary": "Clean-room Singapore statutory reporting: IRAS Audit File (IAF) XML and XSD validation",
    "description": """
Clean-room LGPL-3 replacement for Enterprise l10n_sg_reports built on ANSIS Accounting Reports:
- IRAS Audit File (IAF v2.0.0) XML export with CompInfo, Purchase, Supply, and GLData
- Automated XSD schema validation
- Native compatibility with l10n_sg GST F5 Tax Return report
    """,
    "author": "ANSIS Pte Ltd",
    "website": "https://ansis.com.sg",
    "license": "LGPL-3",
    "countries": ["sg"],
    "depends": [
        "l10n_sg",
        "ansis_account_reports",
    ],
    "auto_install": ["l10n_sg", "ansis_account_reports"],
    "excludes": [
        "l10n_sg_reports",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/account_iras_audit_file_data.xml",
        "views/iras_audit_file_views.xml",
    ],
    "installable": True,
}
