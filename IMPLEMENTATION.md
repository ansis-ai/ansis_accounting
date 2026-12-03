# Technical Implementation & Architecture Guide

## 1. Clean-Room Design Principles

The **ANSIS Accounting Suite** (`18.0.1.0.0`, `LGPL-3`, ANSIS Pte Ltd) is engineered from scratch on top of **Odoo 18.0 Community Edition** (`account` and `l10n_sg`):

- **Zero `OEEL-1` Dependencies or Code:** Every Python model, QWeb template, OWL 2.0 component, XSD/XML builder, and report handler is original `LGPL-3` code.
- **Enterprise-Compatible Schema Parity:** Canonical Odoo Enterprise model and field names (`account.fiscal.year`, `account.reconcile.model`, `account.followup.followup.line`, `unique_import_id`, `deferred_start_date`, `deferred_end_date`, `account.report.expression`, etc.) are preserved so databases cut over cleanly from Enterprise without losing financial configuration or audit trails.
- **Modular 7-Addon Separation:** Follows Enterprise's dependency graph rather than a monolith, so customers can deploy only what they need or install the full suite via `ansis_accountant`.

---

## 2. Module Dependency Graph

```text
account, mail, base
 ├── ansis_account_reports          (Core 6-engine report evaluator, OWL viewer, FX reval, deferrals, budgets, schedules)
 │    ├── ansis_account_accountant  (Fiscal years, lock dates, reconcile wizards, OWL bank rec, prediction)
 │    ├── ansis_account_followup    (Follow-up levels, partner metrics, cron, QWeb PDF letter, report handler)
 │    └── ansis_l10n_sg_reports     (auto_install with l10n_sg; IRAS IAF v2.0.0 XML + XSD validation)
 └── ansis_account_bank_statement_import            (Journal _parse_file framework + SHA-256 unique_import_id)
      └── ansis_account_bank_statement_import_csv   (CSV/TSV/XLSX/XLS parser + DBS/OCBC/UOB SG presets)
           └─────────────────────────┐
                                     ▼
                           ansis_accountant (Umbrella app: application=True + Docs menu + migration script)
```

---

## 3. Core Subsystems

### 3.1 6-Engine `account.report` Evaluator (`ansis_account_reports`)
Extends Community `account.report` without altering upstream schema contracts:

1. **`domain`**: Evaluates AST-parsed Odoo domain formulas on `account.move.line` with subformulas (`sum`, `-sum`, `sum_if_pos`, `sum_if_neg`, `count_rows`), date scopes (`strict_range`, `from_beginning`, `from_fiscalyear`, `to_beginning_of_fiscalyear`, `to_beginning_of_period`, `previous_tax_period`), and analytic/journal/partner filters.
2. **`tax_tags`**: Resolves translatable JSONB `account.account.tag` records and queries posted/draft move lines via Odoo 18 `Query` (`from_clause`, `where_clause`, `self.env.execute_query(SQL(...))`).
3. **`account_codes`**: Supports account code prefix ranges and exclusions (e.g. `10\20`, `-30`).
4. **`aggregation`**: Safe AST arithmetic evaluator combining referenced line codes and column labels (including growth `%` across comparison periods and cross-period carryover expressions).
5. **`external`**: Reads manual/carryover values from `account.report.external.value`.
6. **`custom`**: Delegates to abstract custom handlers inheriting `ansis.account.report.custom.handler`:
   - `ansis.balance.sheet.report.handler` (Current Year Earnings calculation & drill-down)
   - `ansis.cash.flow.report.handler`
   - `ansis.trial.balance.report.handler`
   - `ansis.general.ledger.report.handler`
   - `ansis.partner.ledger.report.handler`
   - `ansis.aged.partner.balance.report.handler`
   - `ansis.generic.tax.report.handler` (Tax Closing entry + Carryover integration)
   - `ansis.bank.reconciliation.report.handler`
   - `ansis.journal.report.handler`
   - `ansis.multicurrency.revaluation.report.handler`
   - `ansis.deferred.report.handler`
   - `ansis.followup.report.handler` (`ansis_account_followup`)
   - `l10n_sg.iras.audit.file.handler` (`ansis_l10n_sg_reports`)

### 3.2 Multi-Company, Budgets, Consolidation & Tax Lifecycle
- **Multi-company / multi-currency consolidation:** `account.report` aggregates across `company_ids`, converting foreign subsidiary balances into the active company currency using `res.currency._convert` at period end/average rates.
- **Budgets (`account.report.budget`, `account.report.budget.item`):** Targets by account/analytic/period rendered as comparison columns inside Profit and Loss and the OWL Report Viewer.
- **Scheduled Reports & Tax Reminders:** Daily crons `cron_ansis_send_scheduled_reports` and `cron_ansis_tax_return_reminders` email generated PDF/XLSX packages or alert tax managers ahead of filing deadlines.

### 3.3 Inline Deferred Revenue & Expense (`ansis_account_reports`)
- Adds `deferred_start_date` and `deferred_end_date` directly onto `account.move.line` and exposes them inside the invoice/bill line list view (`views/account_move_deferred_views.xml`).
- Company settings control `generate_deferred_expense_entries_method` and `generate_deferred_revenue_entries_method` (`on_validation` vs `manual`) and `deferred_amount_computation` (`month` vs `day`).
- When `on_validation` is selected, posting an invoice/bill via `_post()` generates balanced monthly/daily deferral journal entries automatically; when `manual` is selected, accountants review the **Deferred Revenue** / **Deferred Expense** reports and click **Generate Entries**.

### 3.4 Bank Statement Import & Deduplication (`ansis_account_bank_statement_import*`)
- Extends `account.bank.statement.line` with `unique_import_id` backed by a PostgreSQL unique constraint.
- Parses `.csv`, `.tsv`, `.xlsx`, `.xlsm` (`openpyxl`), and `.xls` (`xlrd`) files, auto-detects header rows, handles both signed amount and split Debit/Credit columns, handles ascending/descending running balances, and computes occurrence-indexed SHA-256 hashes so identical legitimate transactions within the same file remain distinct while re-importing the same file is safely skipped.
- Ships out-of-the-box templates for **DBS / POSB Singapore**, **OCBC Singapore**, **UOB Singapore**, and **Generic CSV**.

### 3.5 OWL 2.0 Interactive UI Components
- **Bank Reconciliation Workspace (`ansis_account_accountant`):** Split-pane client action backed by `ansis.bank.rec.service`, supporting statement line navigation, one-click partner/invoice matching, reconcile model suggestion buttons, manual tax/write-off counterpart lines, attachment PDF/image preview, and undo/reset.
- **Accounting Report Viewer (`ansis_account_reports`):** Interactive client action supporting variant switching, date presets & custom ranges, period comparisons + `%` growth, journal/partner/analytic/budget filters, unfold/fold, audit drill-down, inline annotations (`ansis.account.report.annotation`), custom handler buttons (Closing Entry, Generate Entries, Post FX Adjustment, Export IAF XML), and `/ansis_accountant/report/{pdf,xlsx}` downloads.

### 3.6 Singapore Statutory Reports (`ansis_l10n_sg_reports`)
- Auto-installs whenever both `l10n_sg` and `ansis_account_reports` are installed.
- `l10n_sg.iras.audit.file.handler` compiles `<IAF>` (`v2.0.0`) XML containing `<CompInfo>`, `<Purchase>`, `<Supply>`, and `<GLData>`, validates every generated XML against `data/iras_audit_file.xsd` using `lxml.etree.XMLSchema`, and serves downloads through `/ansis_l10n_sg_reports/iaf/xml`.
- Works seamlessly with `l10n_sg`'s native GST F5 tax report definition via `ansis_account_reports`'s `tax_tags` engine.

---

## 4. Key Odoo 18 Engineering Decisions

- **SQL & JSONB tags:** `account.account.tag.name` is JSONB (`translate=True`) in Odoo 18; tag IDs are resolved via ORM search first and passed into `Query` (`from_clause`/`where_clause` + `execute_query(SQL(...))`).
- **Transient Wizard Required Computes:** Required stored computed fields on wizards (`TransientModel`) use `precompute=True` so PostgreSQL `NOT NULL` constraints pass on record creation.
- **Tax Exigibility:** Uses Community's `_get_tax_exigible_domain()` helper rather than assuming removed fields.
- **QWeb PDF Testing:** Test suites pass `force_report_rendering=True` where binary PDF output (rather than HTML fallback in `test_enable`) is asserted.
- **Odoo 18 Views & Access:** All views use Odoo 18 `<list>` and direct attribute expressions (`invisible="..."`, `readonly="..."`, `required="..."`); every custom model defines explicit ACLs in `security/ir.model.access.csv` plus multi-company record rules where applicable.
