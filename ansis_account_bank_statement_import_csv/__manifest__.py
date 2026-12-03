# -*- coding: utf-8 -*-
{
    "name": "ANSIS Bank Statement Import (CSV / XLSX)",
    "version": "18.0.1.0.0",
    "category": "Accounting/Accounting",
    "sequence": 33,
    "summary": "Clean-room CSV / XLSX / XLS Bank Statement Importer with DBS, OCBC, UOB SG Presets",
    "description": """
Clean-room LGPL-3 replacement for Enterprise account_bank_statement_import_csv:
- CSV, TSV, XLSX, XLSM, and XLS statement parser with header auto-detection
- Saved bank column-mapping templates (DBS SG, OCBC SG, UOB SG, Generic CSV)
- Inline custom mapping, live file preview, and save-as-new-template support
    """,
    "author": "ANSIS Pte Ltd",
    "website": "https://ansis.com.sg",
    "license": "LGPL-3",
    "depends": [
        "ansis_account_bank_statement_import",
        "base_import",
    ],
    "excludes": [
        "account_bank_statement_import_csv",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/bank_statement_import_templates.xml",
        "views/account_bank_statement_import_template_views.xml",
        "views/account_journal_views.xml",
        "views/res_config_settings_views.xml",
        "wizard/account_bank_statement_import_views.xml",
    ],
    "installable": True,
    "application": False,
}
