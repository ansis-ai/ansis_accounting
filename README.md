# ANSIS Accounting Suite (Odoo 18.0 Community)

[![License: LGPL-3](https://img.shields.io/badge/License-LGPL--3-blue.svg)](https://www.gnu.org/licenses/lgpl-3.0)
[![Odoo Version](https://img.shields.io/badge/Odoo-18.0%20Community-875A7B.svg)](https://www.odoo.com/)
[![Documentation](https://img.shields.io/badge/Docs-Zensical%20Portal-4F46E5.svg)](https://ansis-ai.github.io/ansis_accounting/)

**Clean-room `LGPL-3` Enterprise Accounting Suite for Odoo 18.0 Community Edition** built by **ANSIS Pte Ltd**, providing schema-compatible parity with Odoo 18 Enterprise accounting across 7 modular addons—with zero `OEEL-1` dependencies and zero Enterprise code copied.

📖 **Full Documentation Portal:** [https://ansis-ai.github.io/ansis_accounting/](https://ansis-ai.github.io/ansis_accounting/)

---

## Architecture: 7 Modular Addons (1:1 Enterprise Parity)

| Module | Replaces (Odoo 18 EE) | Key Capabilities |
| :--- | :--- | :--- |
| `ansis_accountant` | `accountant` | Umbrella application (`application=True`), Accounting menu structure, in-Odoo Documentation link, Enterprise cutover script & runbook |
| `ansis_account_accountant` | `account_accountant` | Fiscal years (`account.fiscal.year`), lock dates & exceptions, invoicing switch threshold, Anglo-Saxon setting, Reconcile & Auto-Reconcile wizards, OWL 2.0 split-pane Bank Reconciliation Workspace, reconcile model rule engine, vendor bill account prediction, PDF/image preview, accounting digest KPI |
| `ansis_account_reports` | `account_reports` | Native 6-engine `account.report` evaluator (`domain`, `tax_tags`, `account_codes`, `aggregation`, `external`, `custom`), OWL `AccountReportViewer`, 12+ dynamic & custom reports, Budgets, Multicurrency Revaluation, Inline Deferrals, Multi-company/multi-currency consolidation, Tax Closing & Carryover, Scheduled Report Send, PDF & XLSX exports |
| `ansis_account_followup` | `account_followup` | Configurable follow-up levels (`account_followup.followup.line`), real-time partner `total_due`/`total_overdue`/`followup_status`, automatic cron reminders, manual reminder & missing info wizards, Follow-up Report & QWeb PDF Follow-up Letter |
| `ansis_account_bank_statement_import` | `account_bank_statement_import` | Pluggable journal `_parse_file()` framework, SHA-256 `unique_import_id` deduplication, dashboard Import button & drag-and-drop attachment import |
| `ansis_account_bank_statement_import_csv` | `account_bank_statement_import_csv` | CSV, TSV, XLSX, XLSM, and XLS statement parser with header auto-detection, DBS / OCBC / UOB Singapore presets, Generic CSV preset, inline custom mapping & live preview |
| `ansis_l10n_sg_reports` | `l10n_sg_reports` | Auto-installed with `l10n_sg`; IRAS Audit File (IAF v2.0.0) XML export (`CompInfo`, `Purchase`, `Supply`, `GLData`), automated XSD schema validation, native compatibility with `l10n_sg` GST F5 return |

---

## Feature Highlights

- **Financial Statements & Dynamic Engine:** Balance Sheet, Profit and Loss (with Budgets, comparisons, and growth `%`), Cash Flow Statement, General Ledger, Trial Balance, Partner Ledger, Aged Receivable / Payable, Bank Reconciliation Report, Executive Summary, Journal Audit, Generic Tax Report, Tax Closing Wizard, Tax Carryover & Deadline Reminders, UI Report Editor, line Annotations, and PDF/XLSX export.
- **Interactive Bank Reconciliation (OWL 2.0):** Split-pane workspace (`ansis.bank.rec.service`), automatic matching rules (`account.reconcile.model`), tolerance handling, multi-currency write-offs, tax adjustments, inline attachment preview (PDF & image), and bulk reconciliation / reset.
- **Inline Deferrals (`on_validation` & `manual`):** Bill/invoice line `deferred_start_date` and `deferred_end_date`, `month` or `day` pro-rata calculation, automatic posting or Deferred Revenue / Deferred Expense reports with one-click **Generate Entries**.
- **Multicurrency Revaluation & Consolidation:** Unrealized FX Gains/Losses report, adjustment & auto-reversing entry wizard, plus multi-company / multi-currency consolidation on dynamic reports.
- **Singapore Localization (`ansis_l10n_sg_reports`):** Generates IRAS-compliant IAF v2.0.0 XML validated against `iras_audit_file.xsd` alongside `l10n_sg` GST F5 tax tag aggregation.
- **Enterprise-to-ANSIS Cutover Tooling:** Idempotent [migrate_from_enterprise.py](ansis_accountant/scripts/migrate_from_enterprise.py) preserving fiscal years, custom reports, bank statement hashes, deferrals, and follow-up levels when transitioning off Odoo Enterprise.

---

## Requirements

- **Odoo:** `18.0` Community Edition (`account`, `mail`, `digest`, `web_tour`, `base_import`, plus `l10n_sg` if using `ansis_l10n_sg_reports`)
- **Python Libraries:** `openpyxl`, `xlrd`, `xlsxwriter`, `lxml` (`psycopg2` for running `migrate_from_enterprise.py`)

---

## Quick Installation

1. Make all 7 module directories available on your Odoo 18 `addons_path` (for example via OCA-style sparse deployment into your deployment addons folder).
2. Install the umbrella app (and `l10n_sg` for Singapore statutory reporting):

```bash
odoo -c /path/to/odoo.conf -d <db_name> -i ansis_accountant --stop-after-init
```

If `l10n_sg` is already installed on `<db_name>`, `ansis_l10n_sg_reports` installs automatically (`auto_install: ['l10n_sg', 'ansis_account_reports']`).

---

## Automated Test Suite

The full 7-module suite has **43 test cases (69 sub-test methods)** verified passing (`0 failed, 0 errors`) against Odoo 18.0 Community:

| Module | Tests | Scope |
| :--- | :---: | :--- |
| `ansis_account_accountant` | 28 | Fiscal years, lock dates, reconcile & auto-reconcile wizards, bank rec engine, vendor bill account prediction, attachment preview |
| `ansis_account_reports` | 18 | All 6 expression engines, core & extended reports, budgets on P&L, consolidation, FX revaluation, deferrals, scheduled send, tax closing, carryover & reminders |
| `ansis_account_bank_statement_import_csv` | 9 | DBS/OCBC/UOB/Generic CSV & XLSX/XLS imports, auto-header detection, template saving |
| `ansis_account_bank_statement_import` | 4 | Framework hooks, SHA-256 `unique_import_id` deduplication, attachment import |
| `ansis_account_followup` | 4 | Follow-up levels, cron automation, manual/missing info wizards, QWeb PDF letter |
| `ansis_accountant` | 3 | Umbrella installation & exclusions |
| `ansis_l10n_sg_reports` | 3 | IRAS IAF v2.0.0 XML export, XSD validation & `l10n_sg` GST F5 |

*(Test method counts are summed per module; Odoo's `--test-tags` runner reports 43 test classes/batches across all 7 modules.)*

Run locally against a test database:

```bash
odoo -c /path/to/odoo.conf -d <test_db> \
  --test-tags /ansis_accountant,/ansis_account_accountant,/ansis_account_reports,/ansis_account_followup,/ansis_account_bank_statement_import,/ansis_account_bank_statement_import_csv,/ansis_l10n_sg_reports \
  --stop-after-init
```

---

## License & Author

- **License:** [LGPL-3](LICENSE)
- **Author:** ANSIS Pte Ltd ([https://ansis.com.sg](https://ansis.com.sg))
- **Clean-Room Guarantee:** Built independently for Odoo 18.0 Community without copying `OEEL-1` source files.
