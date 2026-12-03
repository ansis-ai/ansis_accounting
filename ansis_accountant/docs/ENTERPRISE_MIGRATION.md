# Enterprise-to-ANSIS Accounting Suite Cutover Runbook (Odoo 18.0)

This runbook migrates an existing Odoo 18 Enterprise (`OEEL-1`) accounting database to the clean-room `LGPL-3` **ANSIS Accounting Suite** without losing historical journals, fiscal years, bank statement deduplication hashes, inline deferrals, follow-up levels, or custom reports.

## 1. 1:1 Mirrored Module Mapping

| Odoo 18 Enterprise | ANSIS Clean-Room Replacement (`LGPL-3`) |
|---|---|
| `accountant` | `ansis_accountant` (umbrella `application=True`) |
| `account_accountant` | `ansis_account_accountant` |
| `account_reports` | `ansis_account_reports` |
| `account_bank_statement_import` | `ansis_account_bank_statement_import` |
| `account_bank_statement_import_csv` | `ansis_account_bank_statement_import_csv` |
| `account_followup` | `ansis_account_followup` |
| `l10n_sg_reports` | `ansis_l10n_sg_reports` (`auto_install: ['l10n_sg', 'ansis_account_reports']`) |

## 2. Pre-Cutover Backup

```bash
pg_dump -Fc -f "/var/backups/${DB_NAME}_pre_ansis_$(date +%Y%m%d_%H%M%S).dump" "$DB_NAME"
```

## 3. Dry-Run Audit & Execute Cutover Prep

```bash
python3 scripts/migrate_from_enterprise.py \
  --dsn "dbname=${DB_NAME} host=${PGHOST} user=${PGUSER}" \
  --dry-run

python3 scripts/migrate_from_enterprise.py \
  --dsn "dbname=${DB_NAME} host=${PGHOST} user=${PGUSER}" \
  --execute
```

## 4. Install ANSIS Suite on Community Codebase

```bash
odoo -c /var/lib/odoo/odoo.conf -d "$DB_NAME" \
  -i ansis_accountant \
  -u l10n_sg \
  --stop-after-init
```

`ansis_accountant` installs `ansis_account_accountant`, `ansis_account_reports`, `ansis_account_followup`, `ansis_account_bank_statement_import`, and `ansis_account_bank_statement_import_csv`. If `l10n_sg` is installed, `ansis_l10n_sg_reports` installs automatically.

## 5. Rollback

```bash
pg_restore --clean --if-exists -d "$DB_NAME" "/var/backups/${DB_NAME}_pre_ansis_<timestamp>.dump"
```
