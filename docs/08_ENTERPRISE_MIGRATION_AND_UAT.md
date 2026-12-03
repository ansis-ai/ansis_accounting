# Enterprise Migration & UAT Guide

This guide covers migrating an existing **Odoo 18 Enterprise (`OEEL-1`)** accounting database onto the **ANSIS Accounting Suite (`LGPL-3`)** and validating operational readiness via UAT.

---

## 1. Enterprise-to-ANSIS Cutover Runbook

### 1:1 Module Ownership Mapping

| Odoo 18 Enterprise | ANSIS Clean-Room Replacement (`LGPL-3`) |
| :--- | :--- |
| `accountant` | `ansis_accountant` (umbrella `application=True`) |
| `account_accountant` | `ansis_account_accountant` |
| `account_reports` | `ansis_account_reports` |
| `account_bank_statement_import` | `ansis_account_bank_statement_import` |
| `account_bank_statement_import_csv` | `ansis_account_bank_statement_import_csv` |
| `account_followup` | `ansis_account_followup` |
| `l10n_sg_reports` | `ansis_l10n_sg_reports` |

### Step 1 — Mandatory Database Backup
```bash
pg_dump -Fc -f "/var/backups/${DB_NAME}_pre_ansis_$(date +%Y%m%d_%H%M%S).dump" "$DB_NAME"
```

### Step 2 — Dry-Run & Execute Cutover Script
Run [migrate_from_enterprise.py](https://github.com/ansis-ai/ansis_accounting/blob/18.0/ansis_accountant/scripts/migrate_from_enterprise.py) (from `ansis_accountant/scripts/`) against the stopped database before launching Community Odoo:

```bash
# Audit what will be remapped & preserved
python3 ansis_accountant/scripts/migrate_from_enterprise.py \
  --dsn "dbname=${DB_NAME} host=${PGHOST} user=${PGUSER}" \
  --dry-run

# Apply idempotent ir_model_data & ir_module_module transition
python3 ansis_accountant/scripts/migrate_from_enterprise.py \
  --dsn "dbname=${DB_NAME} host=${PGHOST} user=${PGUSER}" \
  --execute
```

The script preserves `account_fiscal_year`, `account_report`, `account_report_line`, `account_reconcile_model`, `account_followup_followup_line`, `account_bank_statement_line.unique_import_id`, and inline `account_move_line` `deferred_start_date` / `deferred_end_date` records without triggering cascade uninstallation deletes.

### Step 3 — Install ANSIS Suite on Community Codebase
```bash
odoo -c /path/to/odoo.conf -d "$DB_NAME" \
  -i ansis_accountant \
  -u l10n_sg \
  --stop-after-init
```

### Step 4 — Rollback (If Needed)
```bash
pg_restore --clean --if-exists -d "$DB_NAME" "/var/backups/${DB_NAME}_pre_ansis_<timestamp>.dump"
```

---

## 2. Accountant UAT Checklist

1. **Core Controls:** Create a custom Fiscal Year, open **Lock Dates** as Manager, test Reconcile & Auto-Reconcile wizards on open AR/AP lines.
2. **Bank Statement Import:** Import a sample DBS/OCBC/UOB CSV or XLSX file twice on a Bank journal; verify the first import creates lines and the second skips all duplicate hashes cleanly.
3. **Bank Reconciliation Workspace:** Open **Reconcile N Items**, match an invoice, create a manual bank-fee counterpart line, preview an attachment PDF/image, validate, and verify Undo/Reset.
4. **Financial Reports:** Open Balance Sheet, P&L (with comparison + budget), Trial Balance, General Ledger, Partner Ledger, Aged Receivable/Payable; add an annotation, drill down to move lines, and download both **PDF** and **XLSX**.
5. **Tax & Singapore IAF:** Open Tax Report (GST F5 when `l10n_sg` is installed), run **Closing Entry**, and download + validate **IRAS Audit File (IAF)** XML.
6. **Deferrals & FX:** Post a vendor bill with `deferred_start_date`/`deferred_end_date`, check **Deferred Expense**, and run **Adjustment Entry** on **Unrealized Currency Gains/Losses**.
7. **Follow-ups:** Open an overdue customer's Follow-up Report and print the QWeb PDF Follow-up Letter.
