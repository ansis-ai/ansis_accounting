# -*- coding: utf-8 -*-
{
    "name": "ANSIS Payment Follow-ups",
    "version": "18.0.1.0.0",
    "category": "Accounting/Accounting",
    "sequence": 34,
    "summary": "Clean-room Customer Payment Follow-ups & Statements for Odoo 18 Community",
    "description": """
Clean-room LGPL-3 replacement for Odoo Enterprise account_followup:
- Configurable follow-up levels (account_followup.followup.line) per company
- Real-time customer total_due, total_overdue, followup_status, and automatic cron reminders
- Interactive Follow-up & Statement Report integrated with ansis_account_reports
    """,
    "author": "ANSIS Pte Ltd",
    "website": "https://ansis.com.sg",
    "license": "LGPL-3",
    "depends": [
        "ansis_account_reports",
    ],
    "excludes": [
        "account_followup",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/followup_data.xml",
        "views/report_followup_letter.xml",
        "views/account_followup_views.xml",
        "wizard/followup_manual_reminder_views.xml",
        "wizard/followup_missing_information_views.xml",
    ],
    "installable": True,
    "application": False,
}
