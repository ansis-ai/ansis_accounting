# Core Accounting & Controls

Provided by **`ansis_account_accountant`**, these features restore full accounting governance, period closing controls, and rapid journal-item reconciliation in Odoo 18 Community.

---

## 1. Custom Fiscal Years (`account.fiscal.year`)

1. Enable **Fiscal Years** under **Accounting → Configuration → Settings** (assigns `ansis_accountant.group_fiscal_year`, or `ansis_account_accountant.group_fiscal_year`).
2. Open **Accounting → Configuration → Accounting → Fiscal Years**.
3. Define non-standard periods (`name`, `date_from`, `date_to`, `company_id`).
4. Validation constraints block overlapping fiscal year ranges within the same company and enforce `date_from <= date_to`.
5. `res.company.compute_fiscalyear_dates()` automatically honors matching `account.fiscal.year` records across Balance Sheet, Current Year Earnings, and date filters.

---

## 2. Lock Dates & Temporary Exceptions

Open **Accounting → Accounting → Actions → Lock Dates** (`account.change.lock.date`, restricted to `account.group_account_manager`):

- Set company lock dates (Fiscal Year Lock Date, Tax Lock Date, Purchase/Sale Lock Dates, Hard Lock Date) in one modal.
- Manage audited temporary bypass windows under **Accounting → Accounting → Actions → Lock Date Exceptions**.

---

## 3. Company Accounting Settings

Under **Accounting → Configuration → Settings** (`account.group_account_manager`):

- **Invoicing Switch Threshold (`invoicing_switch_threshold`):** Cutover date before which legacy historical invoices/payments are ignored when onboarding a live entity.
- **Anglo-Saxon Accounting (`anglo_saxon_accounting`):** Toggle COGS recognition at delivery/invoicing.
- **Digest Bank & Cash KPI (`kpi_account_bank_cash`):** Extends `digest.digest` to include live Cash & Bank balances in management digest emails.

---

## 4. Manual & Automatic Journal Item Reconciliation

### Reconcile Wizard (`account.reconcile.wizard`)
- Select open journal items (`account.move.line`) on reconcilable accounts (Receivable / Payable / Current) from the list view → **Action → Reconcile**.
- Supports full and partial matching, multi-currency amounts, and **balanced write-offs** with optional tax lines and analytic distribution.
- Rejects draft or non-reconcilable lines with explicit validation errors.

### Auto-Reconcile Wizard (`account.auto.reconcile.wizard`)
- Launch from **Accounting → Accounting → Actions → Auto-Reconcile** or via list selection → **Action → Auto-Reconcile**.
- Supports **One-to-One** exact-match pairing and **Zero-Balance Group** reconciliation by partner/account/currency within a chosen date range.

---

## 5. Vendor Bill Expense Account Prediction

On vendor bills (`in_invoice` / `in_refund`), `account.move.line` predicts the most likely expense account based on historical posted vendor bills for the same partner and product/label keywords (`predict_bill_account()`), speeding up manual AP coding without external AI dependencies.
