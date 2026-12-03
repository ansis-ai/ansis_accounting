# Bank Import & Reconciliation

Bank ingestion (`ansis_account_bank_statement_import` + `ansis_account_bank_statement_import_csv`) and interactive reconciliation (`ansis_account_accountant`) work together to automate daily bank feeds.

---

## 1. Pluggable Statement Import Framework

`ansis_account_bank_statement_import` provides:

- **Journal Extension Point:** `account.journal._parse_file()` and `_import_bank_statement()`, allowing downstream modules (CSV/XLSX now; OFX/QIF/CAMT in future add-ons) to register file parsers cleanly.
- **Deduplication (`unique_import_id`):** Every imported `account.bank.statement.line` stores an occurrence-indexed SHA-256 fingerprint backed by a PostgreSQL unique constraint. Identical same-day transactions within one file (e.g., two \$10.00 transfers on the same date with the same description) are preserved (`#1`, `#2`), while re-uploading the same file safely skips duplicates.
- **Dashboard & Drag-and-Drop:** Adds the **Import File** button on Bank journal Kanban cards and overrides `create_document_from_attachment()` so dropping a bank file directly onto a Bank journal triggers statement import.

---

## 2. CSV / XLSX / XLS Importer & Singapore Bank Presets

`ansis_account_bank_statement_import_csv` supports **`.csv`**, **`.tsv`**, **`.xlsx`**, **`.xlsm`** (via `openpyxl`), and **`.xls`** (via `xlrd`).

### Built-in Templates (**Configuration → Banks → Statement Import Templates**)
1. **DBS / POSB Singapore (CSV / XLSX)**
2. **OCBC Singapore (CSV / XLSX)**
3. **UOB Singapore (CSV / XLSX)**
4. **Generic CSV / Excel (Signed Amount)**

### Smart Parsing Features
- **Header Row Auto-Detection:** Automatically skips bank account summary preamble rows at the top of DBS, OCBC, and UOB exports.
- **Split Debit / Credit or Signed Amount:** Supports both formats natively.
- **Running Balance Detection:** Automatically extracts opening/closing balances whether statements are ordered chronologically (ascending) or reverse-chronologically (descending).
- **Live Preview & Save-As-Template:** Preview parsed transactions inside `account.bank.statement.import` and save ad-hoc column mappings as reusable templates (`account.bank.statement.import.template`).

---

## 3. OWL 2.0 Split-Pane Bank Reconciliation Workspace

Click **Reconcile N Items** on any Bank or Cash journal card in the Accounting Dashboard to open the split-pane workspace (`ansis.bank.rec.service`):

- **Left Pane — Unreconciled Statement Lines:** Displays date, label, partner, foreign currency, amount, attachment indicator, and matched/pending status.
- **Right Pane — Interactive Matching & Workbench:**
  - **Existing Entries Tab:** Search and toggle open invoices, vendor bills, and payments with automatic partial-payment and tolerance handling.
  - **Manual Operations Tab:** Add counterpart write-off lines, bank charges, taxes, and analytic distributions on the fly.
  - **Attachment Preview Tab:** View linked PDF bank advices or receipt images inline without leaving the reconciliation screen.
- **Reconcile Models (`account.reconcile.model`):**
  - **Rule matching:** Auto-matches open entries by amount tolerance, label regex, and partner mapping rules.
  - **Suggestion buttons:** One-click buttons (e.g. Bank Fees, FX Rounding) apply preconfigured counterpart accounts, taxes, and percentages.
- **Validate & Reset:** Posting reconciles all counterpart lines and transitions paid invoices to `paid`/`in_payment`; **Reset** reverses the reconciliation cleanly (`action_undo_reconciliation`).
