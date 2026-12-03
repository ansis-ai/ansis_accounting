# Contributing to ANSIS Accounting Suite

Thank you for contributing to the **ANSIS Accounting Suite** (`LGPL-3`) for Odoo 18.0 Community Edition.

## Clean-Room & Licensing Policy (Strict)

- All contributions **must be original code licensed under `LGPL-3`**.
- **Never copy, adapt, or inspect proprietary Odoo Enterprise (`OEEL-1`) source code** when submitting patches to this repository.
- Preserve schema compatibility (`model._name`, canonical field names) when extending Community models so clean Enterprise-to-ANSIS cutovers remain supported.

## Development Standards (Odoo 18.0)

- **Views:** Always use `<list>` (never `<tree>`) and direct Python attribute expressions (`invisible="..."`, `readonly="..."`, `required="..."` — never deprecated `attrs={}`).
- **Data Load Order:** In `__manifest__.py`, load `security/` CSV & XML before `data/` records before `views/` and `wizard/` XML.
- **Security:** Every new concrete or transient model must declare explicit permissions in `security/ir.model.access.csv` (`group_account_readonly` / `group_account_user` / `group_account_manager`) and multi-company `ir.rule` records for persistent multi-company models.
- **Python 3.10+ / Ruff:** Keep line length ≤ 120 characters and run `pre-commit`.

## Pre-Commit & Linting

```bash
pip install pre-commit
pre-commit install
pre-commit run --all-files
```

## Running the Test Suite

Always add `TransactionCase` / `AccountTestInvoicingCommon` unit tests for new behavior or bug fixes and verify against an Odoo 18.0 Community database:

```bash
odoo -c /path/to/odoo.conf -d <test_db> \
  --test-tags /ansis_accountant,/ansis_account_accountant,/ansis_account_reports,/ansis_account_followup,/ansis_account_bank_statement_import,/ansis_account_bank_statement_import_csv,/ansis_l10n_sg_reports \
  --stop-after-init
```

## Documentation Updates (Option A Standard)

- Documentation lives in `docs/` and is built with **Zensical** (`zensical.toml`).
- **Do not commit generated `site/` output or PDF exports.** GitHub Actions automatically builds and publishes to GitHub Pages on pushes to `18.0`.
- Verify docs locally before opening a PR:

```bash
uv tool run zensical build
```

## Pull Request Checklist

- [ ] Code is 100% original `LGPL-3` (no `OEEL-1` code)
- [ ] Unit test(s) added and passing (`0 failed, 0 errors`)
- [ ] ACL CSV and multi-company rules updated for any new model
- [ ] Views use Odoo 18 `<list>` and direct `invisible`/`readonly`/`required` syntax
- [ ] `docs/`, `CHANGELOG.md`, and `ROADMAP.md` updated if user-facing behavior changed
- [ ] `uv tool run zensical build` succeeds without errors
