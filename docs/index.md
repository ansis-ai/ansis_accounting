# ANSIS Accounting Suite — Odoo 18.0 Community Documentation

Welcome to the official documentation portal for the **ANSIS Accounting Suite** (`18.0.1.0.0`, `LGPL-3`), built by **ANSIS Pte Ltd** as a clean-room replacement for Odoo 18 Enterprise accounting on **Odoo 18.0 Community Edition**.

> **Clean-Room Open Source:** Every addon in this suite is original `LGPL-3` code with zero `OEEL-1` dependencies, while preserving Enterprise-compatible table schemas for seamless database cutover.

---

## Suite Architecture (7 Modular Addons)

| Addon | Role | Replaces (Odoo 18 EE) |
| :--- | :--- | :--- |
| **`ansis_accountant`** | Umbrella application, Accounting top menu, Documentation link & Enterprise cutover tooling | `accountant` |
| **`ansis_account_accountant`** | Fiscal years, lock dates, reconcile & auto-reconcile wizards, OWL Bank Reconciliation Workspace, bill prediction | `account_accountant` |
| **`ansis_account_reports`** | Native 6-engine `account.report` engine, OWL viewer, 12+ reports, budgets, consolidation, FX revaluation, inline deferrals, schedules, PDF/XLSX export | `account_reports` |
| **`ansis_account_followup`** | Multi-level payment follow-ups, customer due/overdue status, automated cron, Follow-up Report & QWeb PDF letter | `account_followup` |
| **`ansis_account_bank_statement_import`** | Pluggable `_parse_file()` import framework, SHA-256 `unique_import_id` deduplication & drag-drop import | `account_bank_statement_import` |
| **`ansis_account_bank_statement_import_csv`** | CSV / TSV / XLSX / XLSM / XLS parser + DBS, OCBC, UOB SG & Generic presets | `account_bank_statement_import_csv` |
| **`ansis_l10n_sg_reports`** | Auto-installed with `l10n_sg`; IRAS Audit File (`IAF v2.0.0`) XML + XSD validation & GST F5 compatibility | `l10n_sg_reports` |

---

## Quick Navigation

- **[Getting Started](01_GETTING_STARTED.md)** — Prerequisites, installation, initial configuration, and Singapore auto-install
- **[Core Accounting & Controls](02_CORE_ACCOUNTING_AND_CONTROLS.md)** — Fiscal years, lock dates, reconciliation wizards, bill prediction
- **[Bank Import & Reconciliation](03_BANK_IMPORT_AND_RECONCILIATION.md)** — SG bank templates (DBS/OCBC/UOB), deduplication, OWL split-pane reconciliation
- **[Financial Reports & Tax](04_FINANCIAL_REPORTS_AND_TAX.md)** — Core & Audit statements, Tax Closing, Tax Carryover, Report Editor, PDF/XLSX export
- **[Extended Automations](05_EXTENDED_AUTOMATIONS.md)** — FX revaluation, Journal Audit, Executive Summary, Inline Deferrals, Payment Follow-ups, Scheduled Send
- **[Singapore Statutory Reporting](06_SINGAPORE_STATUTORY_REPORTS.md)** — IRAS Audit File (IAF v2.0.0) XML/XSD export & `l10n_sg` GST F5
- **[Security Roles & Access Control](07_SECURITY_AND_ROLES.md)** — Groups, record rules, and ACL matrix
- **[Enterprise Migration & UAT](08_ENTERPRISE_MIGRATION_AND_UAT.md)** — Enterprise cutover runbook & UAT checklists
- **[Architecture & Developer Guide](09_ARCHITECTURE_AND_DEVELOPER.md)** — 6 expression engines, custom handlers, OWL components & test runner
