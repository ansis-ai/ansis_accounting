# Getting Started

This guide covers prerequisites, installation, and initial configuration for the **ANSIS Accounting Suite** on Odoo 18.0 Community Edition.

---

## 1. Prerequisites

### Odoo Dependencies
- **Odoo Version:** `18.0` Community Edition (`account`, `mail`, `digest`, `web_tour`, `base_import`)
- **Optional Localization:** `l10n_sg` (triggers automatic installation of `ansis_l10n_sg_reports`)

### Python Packages (Odoo Runtime)
Ensure the following libraries are installed in your Odoo Python environment or Docker image:

| Package | Used By | Purpose |
| :--- | :--- | :--- |
| `xlsxwriter` | `ansis_account_reports` | Native Excel (`.xlsx`) financial report exports |
| `openpyxl` | `ansis_account_bank_statement_import_csv` | Reading `.xlsx` / `.xlsm` bank statements |
| `xlrd` | `ansis_account_bank_statement_import_csv` | Reading legacy `.xls` bank statements |
| `lxml` | `ansis_l10n_sg_reports` | IRAS Audit File (IAF) XML generation and XSD validation |
| `psycopg2` | `ansis_accountant/scripts/migrate_from_enterprise.py` | Only required when executing an Enterprise-to-ANSIS database cutover |

---

## 2. Deployment & Installation

1. **Add the 7 modules to your Odoo `addons_path`:**
   - Either deploy cleanly via `18.0.oca.yml` into your deployment addons folder (e.g. `PW_ADDONS.18.0/OCA/`), or mount the suite repository folder on your Odoo `addons_path`.
2. **Install the umbrella application (`ansis_accountant`):**

```bash
odoo -c /path/to/odoo.conf -d <db_name> -i ansis_accountant --stop-after-init
```

Installing `ansis_accountant` automatically installs:
- `ansis_account_reports`
- `ansis_account_accountant`
- `ansis_account_followup`
- `ansis_account_bank_statement_import`
- `ansis_account_bank_statement_import_csv`

If `l10n_sg` is already installed (or installed later), **`ansis_l10n_sg_reports`** installs automatically via `auto_install: ["l10n_sg", "ansis_account_reports"]`.

> [!NOTE]
> The ANSIS modules declare `excludes` against `accountant`, `account_accountant`, `account_reports`, `account_followup`, `account_bank_statement_import`, `account_bank_statement_import_csv`, `l10n_sg_reports`, `base_accounting_kit`, and `dynamic_accounts_report` to prevent conflicting Enterprise or third-party accounting overrides from being installed simultaneously.

---

## 3. First-Time Configuration Checklist

After installing, open the **Accounting** app and navigate to **Configuration → Settings**:

1. **Fiscal Year & Thresholds:** Verify Fiscal Year **Last Day**, enable **Fiscal Years** (`group_fiscal_year`) if non-12-month periods are required, and set **Invoicing Switch Threshold** or **Anglo-Saxon Accounting** if applicable.
2. **Default Accounts & Journals:** Confirm **Multicurrency Revaluation** journal/gain/loss accounts, **Deferred Revenue** and **Deferred Expense** journal/accounts, and Tax Return **Periodicity** & **Deadline Reminder** email recipients.
3. **Follow-up Levels:** Review or customize **Configuration → Invoicing → Follow-up Levels** (`account_followup.followup.line`).
4. **Bank Statement Presets:** Verify **Configuration → Banks → Statement Import Templates** for DBS, OCBC, UOB, or custom bank CSV/XLSX layouts.
5. **Documentation Shortcut:** Users with read-only or higher accounting access can open this manual anytime from **Accounting → Configuration → Documentation**.
