# Security Roles & Access Control

The **ANSIS Accounting Suite** follows Odoo 18's standard role hierarchy while restricting destructive closing actions, custom fiscal years, and settings to Accounting Managers.

---

## 1. Security Groups

| Group XML ID | Inherits / Implies | Key Capabilities |
| :--- | :--- | :--- |
| `account.group_account_readonly` | Read-only Accountant | View financial & statutory reports, fiscal years, annotations, schedules, budgets, follow-up levels, statement templates, and Documentation |
| `account.group_account_user` | Accountant (`group_account_readonly` + postings) | Import bank statements, run OWL Bank Reconciliation, execute Reconcile/Auto-Reconcile/Tax Closing/FX Revaluation/Follow-up wizards, create/edit report annotations, budgets & schedules |
| `account.group_account_manager` | Billing Administrator / Adviser (`implies account.group_account_user`) | Full CRUD on `account.fiscal.year`, run `account.change.lock.date`, manage lock exceptions, edit report definitions, configure Company accounting/deferral/tax settings |
| `ansis_account_accountant.group_fiscal_year` | Hidden feature toggle | Unlocks **Configuration → Accounting → Fiscal Years** menu & multi-period fiscal year management |

---

## 2. Multi-Company Isolation (`ir.rule`)

Persistent configuration and company-scoped models enforce multi-company isolation (`[('company_id', 'in', company_ids)]`), including `account.fiscal.year` (`account_fiscal_year_comp_rule`) and report queries filtered by `options["company_ids"]` inside `account.report`.

---

## 3. Model Access Control Matrix

| Model | Read-Only (`group_account_readonly`) | Accountant (`group_account_user`) | Adviser (`group_account_manager`) |
| :--- | :---: | :---: | :---: |
| `account.fiscal.year` | Read | Read | Read / Write / Create / Unlink |
| `account.change.lock.date` | — | — | Full (Wizard) |
| `account.reconcile.wizard` | — | Full (Wizard) | Full (Wizard) |
| `account.auto.reconcile.wizard` | — | Full (Wizard) | Full (Wizard) |
| `account.bank.statement.import` | — | Full (Wizard) | Full (Wizard) |
| `account.bank.statement.import.template` | Read | Full | Full |
| `ansis.account.report.annotation` | Read | Full | Full |
| `ansis.account.report.schedule` | Read | Full | Full |
| `account.report.budget` / `.item` | Read | Full | Full |
| `account.tax.closing.wizard` | — | Full (Wizard) | Full (Wizard) |
| `account.multicurrency.revaluation.wizard` / `.line` | — | Full (Wizard) | Full (Wizard) |
| `account.report.send.wizard` | — | Full (Wizard) | Full (Wizard) |
| `account_followup.followup.line` | Read | Full | Full |
| `account_followup.manual_reminder` | — | Full (Wizard) | Full (Wizard) |
| `account_followup.missing.information.wizard` | — | Full (Wizard) | Full (Wizard) |
