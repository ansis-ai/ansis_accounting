# Changelog

All notable changes to the **ANSIS Accounting Suite** are documented in this file.

## [18.0.1.0.0] - 2026-12-03

### Added
- **Initial clean-room LGPL-3 release** across 7 modular Odoo 18.0 Community addons:
  - **`ansis_accountant`**: Umbrella application, Accounting menu organization, in-Odoo Zensical Documentation link, and Enterprise cutover tooling (`scripts/migrate_from_enterprise.py`, `docs/ENTERPRISE_MIGRATION.md`).
  - **`ansis_account_accountant`**: Fiscal years (`account.fiscal.year`), lock dates & lock exceptions, invoicing switch threshold, Anglo-Saxon setting, Reconcile & Auto-Reconcile wizards, OWL 2.0 split-pane Bank Reconciliation Workspace, reconcile model rule engine, vendor bill account prediction, PDF/image attachment preview, and accounting digest KPI (`kpi_account_bank_cash`).
  - **`ansis_account_reports`**: Full 6-engine `account.report` evaluator, OWL `AccountReportViewer`, UI Report Editor, line annotations, PDF & XLSX exports, 12+ reports (Balance Sheet, P&L with Budgets, Cash Flow, GL, Trial Balance, Partner Ledger, Aged AR/AP, Bank Reconciliation Report, Executive Summary, Journal Audit, Generic Tax Report, Unrealized Currency Gains/Losses, Deferred Revenue/Expense), multi-company consolidation, Tax Closing Wizard, Tax Carryover, deadline reminders, and Scheduled Report Send (`ansis.account.report.schedule`).
  - **`ansis_account_followup`**: Multi-level payment follow-ups (`account_followup.followup.line`), real-time customer due/overdue status, automated follow-up cron, manual reminder & missing info wizards, Follow-up Report, and QWeb PDF Follow-up Letter.
  - **`ansis_account_bank_statement_import`**: Pluggable statement parsing framework, SHA-256 `unique_import_id` deduplication, dashboard Import button, and drag-and-drop attachment import.
  - **`ansis_account_bank_statement_import_csv`**: CSV, TSV, XLSX, XLSM, and XLS statement parser with header auto-detection and presets for DBS / POSB SG, OCBC SG, UOB SG, and Generic CSV.
  - **`ansis_l10n_sg_reports`**: Singapore IRAS Audit File (`IAF v2.0.0`) XML generator & XSD schema validation, auto-installed with `l10n_sg`, plus full compatibility with `l10n_sg` GST F5 return.
- **Option A Zensical Documentation Portal**: Numbered user, operations, security, migration, UAT, and developer documentation (`docs/`) with GitHub Actions auto-deploy to GitHub Pages.
