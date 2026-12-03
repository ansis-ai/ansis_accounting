# Extended Automations (FX Revaluation, Deferrals, Follow-ups & Schedules)

This chapter covers month-end closing automations (`ansis_account_reports`) and accounts-receivable collection workflows (`ansis_account_followup`).

---

## 1. Multicurrency Revaluation (`ansis.multicurrency.revaluation.report.handler`)

Open **Reporting → Audit Reports → Unrealized Currency Gains/Losses**:

- Computes open foreign-currency balances per currency and account (`Balance in Foreign Currency`, `Rate`, `Balance at Closing Rate`, `Historical Balance`, and `Adjustment`).
- Click **Adjustment Entry** in the report toolbar to launch `account.multicurrency.revaluation.wizard`:
  - Configure Revaluation Date, Reversal Date (e.g. first day of next month), Miscellaneous Journal, Unrealized Gain Account, and Unrealized Loss Account.
  - Generates a balanced **FX Adjustment** journal entry and an automatic **Reversing Entry** on the reversal date.

---

## 2. Inline Deferred Revenue & Deferred Expense (`ansis.deferred.report.handler`)

Unlike legacy Asset-based deferrals, Odoo 18 style deferrals work **inline directly on invoice and vendor bill lines**:

1. **Line Fields (`account.move.line`):** Set **`Start Date`** (`deferred_start_date`) and **`End Date`** (`deferred_end_date`) on any customer invoice or vendor bill line.
2. **Company Configuration (`Configuration → Settings`):**
   - **Deferred Journal:** Misc journal used for recognition entries
   - **Deferred Expense Account** / **Deferred Revenue Account**
   - **Generate Expense Entries / Generate Revenue Entries:**
     - `on_validation`: Posting an invoice/bill via `_post()` generates all monthly/daily recognition entries immediately.
     - `manual`: Recognition entries are deferred until reviewed in the report.
   - **Computation Method (`deferred_amount_computation`):** `month` (equal monthly slices) or `day` (exact calendar-day pro-rata).
3. **Management Reports & Manual Generation:**
   - Open **Reporting → Management → Deferred Revenue** or **Deferred Expense**.
   - In `manual` mode, click **Generate Entries** from the report toolbar to create all missing recognition entries up to the report cutoff date.

---

## 3. Multi-Company Consolidation & Budgets

- **Multi-Company Consolidation:** Select multiple companies in the OWL Report Viewer toolbar; foreign-currency company balances convert automatically to the active company's currency.
- **Budgets (`account.report.budget` & `account.report.budget.item`):** Configure monthly/annual targets by account or analytic account and select budgets inside **Profit and Loss** to compare Actual vs. Budget.

---

## 4. Scheduled Report Send (`ansis.account.report.schedule`)

- Configure recurring financial report deliveries via **Scheduled Reports** or launch **`account.report.send.wizard`** to queue/email PDF or XLSX report snapshots.
- Daily cron **`ANSIS Accounting: Send Scheduled Reports`** evaluates active schedules and delivers attachments by email to configured recipients.

---

## 5. Payment Follow-ups (`ansis_account_followup`)

Restores full Odoo 18 Accounts Receivable follow-up automation:

- **Follow-up Levels (`account_followup.followup.line`):** Configure overdue day thresholds (`delay`), email sending (`send_email` + `mail_template_id`), SMS flag (`send_sms`), follow-up activities (`create_activity`, `activity_summary`, `activity_note`), and `auto_execute` per company.
- **Partner Follow-up Metrics (`res.partner`):** Live tracking of `followup_status`, `followup_line_id`, `total_due`, `total_overdue`, `followup_reminder_type`, `followup_next_action_date`, and `followup_responsible_id` on the Partner Invoicing tab.
- **Interactive Follow-up Report (`ansis.followup.report.handler`):** View overdue customers, launch the **Manual Reminder** wizard (`account_followup.manual_reminder`), detect missing partner contact details (`account_followup.missing.information.wizard`), or print the **QWeb PDF Follow-up Letter**.
- **Automated Cron Execution:** Scheduled job evaluates eligible overdue partners and automatically executes `auto_execute` follow-up levels.
