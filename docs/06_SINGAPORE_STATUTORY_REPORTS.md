# Singapore Statutory Reporting (IRAS IAF & GST)

Provided by **`ansis_l10n_sg_reports`** (built cleanly on top of Odoo Community's `l10n_sg` and `ansis_account_reports`), this module delivers statutory Singapore tax and audit compliance.

---

## 1. Automatic Installation

`ansis_l10n_sg_reports` declares:

```python
"depends": ["l10n_sg", "ansis_account_reports"],
"auto_install": ["l10n_sg", "ansis_account_reports"],
```

Whenever a database has **Singapore Accounting (`l10n_sg`)** and **ANSIS Accounting Reports (`ansis_account_reports`)** installed, `ansis_l10n_sg_reports` installs automatically—no manual activation needed.

---

## 2. GST F5 Tax Return Compatibility

Because **`ansis_account_reports`** natively implements Odoo's `tax_tags` expression engine (resolving translatable JSONB `account.account.tag` records and applying Community's `_get_tax_exigible_domain()`), **`l10n_sg`'s official GST F5 Tax Report** renders out of the box inside **Reporting → Statement Reports → Tax Report**, complete with Box 1–8 totals, drill-down to invoice/bill lines, PDF/XLSX export, and **Tax Closing Wizard**.

---

## 3. IRAS Audit File (`IAF v2.0.0`) Export & XSD Validation

Open **Reporting → Audit Reports → IRAS Audit File (IAF)** (`l10n_sg.iras.audit.file.handler`):

### Report Preview
- Summarizes transactions for the chosen date range across IAF sections (`CompInfo`, `Purchase`, `Supply`, `GLData`) with currency totals and drill-down support.

### Exporting & Validating XML
1. Select your desired period (e.g., GST quarter or financial year).
2. Click **Export IAF (XML)** in the report toolbar (calls `/ansis_l10n_sg_reports/iaf/xml`).
3. The backend generates the complete **IAF Version `2.0.0`** XML structure:
   - **`<CompInfo>`:** Company name, Singapore UEN (`l10n_sg_unique_entity_number`), GST number (`vat`), period start/end, `IAFCreationDate`, product name/version.
   - **`<Purchase>`:** Posted vendor bills/credit notes (`in_invoice`, `in_refund`) with supplier UEN/name, permit number (`l10n_sg_permit_number`), foreign currency & SGD values.
   - **`<Supply>`:** Posted customer invoices/credit notes (`out_invoice`, `out_refund`) with customer details and GST/SGD amounts.
   - **`<GLData>`:** Posted General Ledger journal entries with running balance parity.
4. **Automated XSD Validation (`data/iras_audit_file.xsd`):** Before returning the download, `generate_iaf_xml(..., validate_xsd=True)` validates the generated XML tree against `iras_audit_file.xsd` via `lxml.etree.XMLSchema`, raising an explicit error if any mandatory statutory attribute is missing.
