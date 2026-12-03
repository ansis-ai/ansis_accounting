# Architecture & Developer Guide

Reference for Odoo engineers maintaining, extending, or deploying the **ANSIS Accounting Suite**.

---

## 1. Repository & Deployment Structure

This repository follows the multi-addon **Option 1** layout (matching OCA and multi-module Odoo suites):

```text
ansis_accounting/
├── zensical.toml                          # Documentation portal config (Option A)
├── .github/workflows/docs.yml             # GitHub Pages auto-deploy
├── docs/                                  # Zensical Markdown manual (01–09)
├── ansis_accountant/                      # Umbrella app + cutover script + Docs menu
├── ansis_account_accountant/              # Core accounting, fiscal years, OWL bank rec
├── ansis_account_reports/                 # 6-engine report core, OWL viewer, extended reports
├── ansis_account_followup/                # Payment follow-ups + PDF letter + handler
├── ansis_account_bank_statement_import/   # _parse_file() framework + SHA-256 unique_import_id
├── ansis_account_bank_statement_import_csv/ # CSV/XLSX/XLS parser + SG bank presets
└── ansis_l10n_sg_reports/                 # IRAS IAF v2.0.0 XML + XSD validation
```

When deploying via `cstation github repo clone` (`18.0.oca.yml`), include all 7 modules in `includes:` targeting your deployment addons folder (e.g. `OCA/`) so Odoo discovers every `__manifest__.py` at depth 1.

---

## 2. Extending Reports with Custom Handlers

Custom reports inherit `ansis.account.report.custom.handler`:

```python
class MyCustomHandler(models.AbstractModel):
    _name = "my.custom.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Custom Report Handler"

    def _get_custom_buttons(self, report, options):
        return [{"key": "my_action", "name": "Run Action", "primary": True}]

    def _dynamic_lines_generator(self, report, options):
        cols = [self._make_col(report, 100.0, col_meta, auditable=True) for col_meta in options["columns"]]
        return [self._make_line("line_1", "Sample Row", cols, level=1)]

    def _button_my_action(self, report, options):
        return {"type": "ir.actions.act_window", ...}
```

Key base helpers provided on `ansis.account.report.custom.handler`:
- `_make_col(report, value, col_meta, auditable=False, blank_if_zero=None)`
- `_make_str_col(value, col_meta)`
- `_make_line(line_id, name, columns, level=0, unfoldable=False, unfolded=False, parent_id=None)`
- Period domains via `report._get_period_domain(options, period, date_scope="strict_range")`

---

## 3. HTTP Endpoints

| Route | Module | Purpose |
| :--- | :--- | :--- |
| `/ansis_accountant/report/xlsx` | `ansis_account_reports` | Stream generated `xlsxwriter` report workbook |
| `/ansis_accountant/report/pdf` | `ansis_account_reports` | Stream `wkhtmltopdf` QWeb report PDF |
| `/ansis_l10n_sg_reports/iaf/xml` | `ansis_l10n_sg_reports` | Stream XSD-validated IRAS IAF v2.0.0 XML |

---

## 4. OWL 2.0 Frontend Assets

- **Bank Reconciliation:** `ansis_account_accountant/static/src/components/bank_reconciliation/bank_reconciliation.{js,xml,scss}` (`BankReconciliationWorkspace`)
- **Report Viewer:** `ansis_account_reports/static/src/components/account_report/account_report.{js,xml,scss}` (`AccountReportViewer`)

---

## 5. Running the Full Automated Test Suite

```bash
odoo -c /path/to/odoo.conf -d <test_db> \
  -u ansis_accountant,ansis_account_accountant,ansis_account_reports,ansis_account_followup,ansis_account_bank_statement_import,ansis_account_bank_statement_import_csv,ansis_l10n_sg_reports \
  --test-tags /ansis_accountant,/ansis_account_accountant,/ansis_account_reports,/ansis_account_followup,/ansis_account_bank_statement_import,/ansis_account_bank_statement_import_csv,/ansis_l10n_sg_reports \
  --stop-after-init --workers=0 --max-cron-threads=0
```

---

## 6. Building Docs Locally

```bash
uv tool run zensical build
```

> Do not commit the generated `site/` folder. Pushes to `18.0` automatically build and publish via `.github/workflows/docs.yml`.
