# Product & Engineering Roadmap: ANSIS Accounting Suite

This roadmap tracks delivered capabilities (`18.0.1.0.0`) and planned release horizons for the 7-module **ANSIS Accounting Suite** on Odoo 18 Community (`LGPL-3`).

---

## Release Horizons

| Horizon | Target Scope | Status |
| :--- | :--- | :--- |
| **v18.0.1.0.0 (M1–M6)** | Full clean-room Enterprise accounting parity across 7 modular addons + SG IRAS IAF + migration runbook | **DONE (Verified 0 failed, 0 errors)** |
| **v18.0.2.0.0 (Q1 2027)** | Direct bank format parsers (`OFX`, `QIF`, `CAMT.053`), GIRO/FAST batch exports, live UI Playwright/Tour CI | Planned |
| **v18.0.3.0.0 (Q2 2027)** | Fixed Assets & Depreciation Schedules (`account.asset` parity), Inter-company elimination rules | Planned |
| **v20.0.1.0.0 (Mid-2027)** | Forward-port `18.0` → `20.0` branch (Paper Muncher PDF, simplified access rights, parent accounts) ahead of Odoo 18 EOL | Planned |

---

## Completed Milestones (v18.0.1.0.0)

### M1 — Core Accounting & Controls (`ansis_account_accountant`)
- Custom `account.fiscal.year`, `group_fiscal_year`, multi-company record rules
- Lock Date & Lock Exception management + `account.change.lock.date` wizard
- `invoicing_switch_threshold`, `anglo_saxon_accounting`, `predict_bill_account()`
- Manual `account.reconcile.wizard` & `account.auto.reconcile.wizard`
- `digest.digest` bank & cash KPI (`kpi_account_bank_cash`)

### M2 — Bank Statement Import & SG Presets (`ansis_account_bank_statement_import*`)
- Pluggable journal `_parse_file()` extension point & drag-drop `create_document_from_attachment()`
- Occurrence-indexed SHA-256 `unique_import_id` deduplication with SQL unique constraint
- CSV, TSV, XLSX, XLSM, XLS parser with header row auto-detection
- Built-in Singapore bank presets: **DBS / POSB**, **OCBC**, **UOB**, plus **Generic CSV**

### M3 — Interactive Bank Reconciliation (`ansis_account_accountant`)
- OWL 2.0 split-pane `BankReconciliationWorkspace` client action & `ansis.bank.rec.service`
- Match rule engine (`account.reconcile.model`), tolerance matching, partial payments, multi-currency write-offs, tax counterpart lines
- PDF and image statement-line attachment preview inside reconciliation pane

### M4 — Financial Reports Engine & Core Statements (`ansis_account_reports`)
- Native 6-engine `account.report` engine (`domain`, `tax_tags`, `account_codes`, `aggregation`, `external`, `custom`)
- Interactive OWL `AccountReportViewer` (period presets, comparisons, growth %, unfold/fold, search, audit drill-down, `ansis.account.report.annotation`)
- Balance Sheet, P&L, Cash Flow, General Ledger, Trial Balance, Partner Ledger, Aged Receivable/Payable, Bank Reconciliation Report, Generic Tax Report
- Tax Closing Wizard (`account.tax.closing.wizard`), Tax Carryover (`_carryover_*` & explicit targets), PDF (`wkhtmltopdf`) & native `xlsxwriter` XLSX exports

### M5 — Extended Reports, Deferrals, Follow-ups & Automations (`ansis_account_reports`, `ansis_account_followup`)
- **Budgets & Consolidation:** `account.report.budget` + items wired into P&L & OWL viewer; multi-company multi-currency rate conversion & consolidation
- **Multicurrency FX Revaluation:** Unrealized Currency Gains/Losses report + `account.multicurrency.revaluation.wizard` generating auto-reversing FX adjustment entries
- **Journal Audit & Executive Summary:** Journal Audit report, Analytic filtering, and KPI ratios dashboard
- **Inline Deferrals:** `deferred_start_date` & `deferred_end_date` on `account.move.line`, `on_validation` vs `manual` generation, `month` vs `day` pro-rata methods, Deferred Revenue & Deferred Expense reports with **Generate Entries** action
- **Payment Follow-ups:** `account_followup.followup.line`, customer follow-up status & overdue balances, automated cron reminders, manual reminder & missing-info wizards, Follow-up Report & QWeb PDF Follow-up Letter
- **Tax Reminders & Scheduled Reports:** Filing deadline reminder cron (`res.company`) and `ansis.account.report.schedule` + `account.report.send.wizard`

### M6 — Singapore Statutory Reports, Cutover Tooling & Modular Split (`ansis_l10n_sg_reports`, `ansis_accountant`)
- Clean 7-module architecture with `ansis_accountant` umbrella app
- IRAS Audit File (`l10n_sg.iras.audit.file.handler`) IAF v2.0.0 XML export + automated `iras_audit_file.xsd` validation + `l10n_sg` GST F5 verification
- Idempotent Enterprise-to-ANSIS database cutover script ([migrate_from_enterprise.py](ansis_accountant/scripts/migrate_from_enterprise.py)) and [ENTERPRISE_MIGRATION.md](ansis_accountant/docs/ENTERPRISE_MIGRATION.md)
- Zensical Option A documentation portal & GitHub Pages workflow

---

## Next Planned Horizons

### v18.0.2.0.0 — Bank Formats, GIRO/FAST & CI Tours
- Companion statement parsers on `ansis_account_bank_statement_import`: `OFX`/`QFX`, `QIF`, and `CAMT.053`
- Singapore GIRO / FAST vendor payment batch file export (`ansis_l10n_sg_batch_payment`)
- Automated GitHub Actions Odoo 18 test runner & OWL `web_tour` UI assertions

### v18.0.3.0.0 — Fixed Assets & Advanced Consolidation
- Fixed Assets register, depreciation boards, disposal & pro-rata monthly posting (`account.asset` parity)
- Automated inter-company elimination journal entries on consolidated Balance Sheet & P&L

### v20.0.1.0.0 — Odoo 20 Readiness
- Forward-port to branch `20.0` adopting Paper Muncher PDF generation and Odoo 20's simplified access-right domains ahead of Odoo 18 EOL (Sep 2027)
