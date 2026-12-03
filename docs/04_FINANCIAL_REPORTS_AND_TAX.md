# Financial Reports & Tax

Powered by **`ansis_account_reports`**, the native reporting subsystem implements Odoo's 6-engine `account.report` architecture without proprietary Enterprise dependencies.

---

## 1. Interactive OWL Report Viewer (`AccountReportViewer`)

Every dynamic and custom report opens in an interactive OWL 2.0 client action supporting:

- **Date Presets & Custom Ranges:** This Month, This Quarter, This Financial Year, Today, Last Month/Quarter/Year, or custom From/To dates.
- **Period Comparisons & Growth `%`:** Compare against Previous Period or Same Period Last Year with automatic `%` variance columns.
- **Budgets:** Compare actuals against **`account.report.budget`** targets on P&L.
- **Filters:** Journals, Partners, Analytic Accounts, Include Drafts, Unfold All, Hide Zero Lines, Multi-Company selection, and Search Bar.
- **Drill-Down & Audit:** Click any auditable figure to jump directly to the underlying `account.move.line` records.
- **Annotations (`ansis.account.report.annotation`):** Attach persistent review notes directly to specific report lines and periods.
- **Exports:** One-click **PDF** (`wkhtmltopdf` QWeb report) and **XLSX** (`xlsxwriter` native formatted workbook) via `/ansis_accountant/report/{pdf,xlsx}`.

---

## 2. Standard Reports Catalogue

### Statement Reports (**Reporting → Statement Reports**)
- **Balance Sheet** (includes computed Current Year Earnings and Prior Years Unallocated Earnings)
- **Profit and Loss** (supports Budget comparisons and Analytic filters)
- **Cash Flow Statement** (Operating, Investing, Financing & Opening/Closing Cash reconciliation)
- **Tax Report** (Generic `tax_tags` engine + country localization variants such as Singapore GST F5)
- **Executive Summary** (Cash, Profitability, Balance Sheet ratios, Working Capital KPIs)

### Audit Reports (**Reporting → Audit Reports**)
- **General Ledger** (foldable accounts with opening balance, Debit/Credit/Balance, and partner/analytic lines)
- **Trial Balance** (Initial Balance, Period Debit/Credit, Ending Balance across accounts)
- **Bank Reconciliation Report** (Book balance vs Unreconciled Statement Lines / Outstanding Receipts & Payments)
- **Journal Audit** (grouped by journal with entry sequence verification and tax summary)
- **Unrealized Currency Gains/Losses** (detailed in [Extended Automations](05_EXTENDED_AUTOMATIONS.md))

### Partner Reports (**Reporting → Partner Reports**)
- **Partner Ledger** (foldable customer/supplier history with initial and running balances)
- **Aged Receivable** & **Aged Payable** (Current / Not Due, 1–30, 31–60, 61–90, 91–120, >120 days buckets based on `date_maturity`)

---

## 3. Tax Closing, Carryover & Filing Deadline Reminders

- **Tax Closing Wizard (`account.tax.closing.wizard`):** Trigger **Closing Entry** directly from the Tax Report toolbar to net GST/VAT Output & Input accounts into your Tax Payable/Receivable account and advance the **Tax Lock Date** safely.
- **Tax Carryover:** Negative or carryover-tagged tax boxes (`carryover_target` / `_carryover_*` / `_applied_carryover_balance`) automatically carry credit balances forward across periods.
- **Tax Deadline Reminders (`res.company`):** Daily cron **`ANSIS Accounting: Tax Return Deadline Reminders`** checks configured tax periodicity and emails designated recipients ahead of upcoming filing deadlines.

---

## 4. UI Report Editor & Custom Reports

Account Managers (**Configuration → Accounting → Reporting → Accounting Reports**) can create or customize `account.report` definitions, columns, lines, `groupby` fields (`account_id`, `partner_id`, etc.), and expressions using all 6 engines (`domain`, `tax_tags`, `account_codes`, `aggregation`, `external`, `custom`).
