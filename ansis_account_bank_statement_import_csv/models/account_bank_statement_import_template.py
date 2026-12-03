# -*- coding: utf-8 -*-
import csv
from datetime import date, datetime
import hashlib
import io
import os
import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError

try:
    import openpyxl
except ImportError:
    openpyxl = None

try:
    import xlrd
except ImportError:
    xlrd = None


FALLBACK_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d %b %Y",
    "%d-%b-%Y",
    "%d %B %Y",
    "%d-%B-%Y",
    "%Y/%m/%d",
    "%m/%d/%Y",
    "%d.%m.%Y",
    "%Y%m%d",
)

CURRENCY_PREFIX_RE = re.compile(
    r"^(?:SGD|USD|EUR|GBP|MYR|AUD|HKD|JPY|CNY|S\$|RM|US\$|\$|€|£)\s*",
    re.IGNORECASE,
)

FOOTER_KEYWORDS = (
    "total",
    "opening balance",
    "closing balance",
    "ending balance",
    "brought forward",
    "carried forward",
)


class AccountBankStatementImportTemplate(models.Model):
    _name = "account.bank.statement.import.template"
    _description = "Bank Statement Import Template"
    _order = "sequence asc, name asc"

    name = fields.Char(string="Template Name", required=True)
    code = fields.Char(string="Code")
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        help="Leave empty to share across all companies.",
    )
    file_type = fields.Selection(
        selection=[
            ("auto", "Auto-detect (CSV / XLSX / XLS)"),
            ("csv", "CSV / Text"),
            ("xlsx", "Excel (XLSX / XLS)"),
        ],
        string="File Type",
        default="auto",
        required=True,
    )
    encoding = fields.Char(string="Encoding", default="utf-8-sig")
    delimiter = fields.Char(string="CSV Delimiter", default=",")
    skip_rows = fields.Integer(
        string="Skip Header Rows",
        default=0,
        help="Number of leading metadata rows to skip when auto-detect header is disabled.",
    )
    auto_detect_header = fields.Boolean(
        string="Auto-Detect Header Row",
        default=True,
        help="Scan the first 25 rows to locate the header row matching the mapped columns.",
    )
    has_header = fields.Boolean(string="File Has Header Row", default=True)
    date_format = fields.Char(string="Date Format", default="%Y-%m-%d")
    decimal_separator = fields.Char(string="Decimal Separator", default=".")
    thousands_separator = fields.Char(string="Thousands Separator", default=",")
    amount_mode = fields.Selection(
        selection=[
            ("signed", "Single Signed Amount Column"),
            ("debit_credit", "Separate Debit & Credit Columns"),
        ],
        string="Amount Mode",
        default="signed",
        required=True,
    )
    invert_sign = fields.Boolean(
        string="Invert Amount Sign",
        default=False,
        help="Flip +/- sign on parsed amounts.",
    )

    date_column = fields.Char(
        string="Date Column",
        required=True,
        default="Date",
        help="Header name(s) separated by commas, or 1-based column number.",
    )
    label_column = fields.Char(
        string="Label / Description Column",
        required=True,
        default="Label,Description",
        help="Header name(s) separated by commas, or 1-based column number.",
    )
    amount_column = fields.Char(
        string="Amount Column",
        default="Amount",
    )
    debit_column = fields.Char(
        string="Debit / Withdrawal Column",
        default="Debit,Withdrawal,Withdrawals",
    )
    credit_column = fields.Char(
        string="Credit / Deposit Column",
        default="Credit,Deposit,Deposits",
    )
    partner_column = fields.Char(string="Partner Column")
    ref_column = fields.Char(string="Reference Column")
    unique_id_column = fields.Char(string="Unique ID Column")
    balance_column = fields.Char(string="Running Balance Column")
    currency_column = fields.Char(string="Foreign Currency Column")
    foreign_amount_column = fields.Char(string="Foreign Amount Column")

    # -------------------------------------------------------------------------
    # RAW FILE READING
    # -------------------------------------------------------------------------

    def _detect_format(self, filename, data_bytes):
        ext = os.path.splitext(filename or "")[1].lower()
        if ext in (".xlsx", ".xlsm"):
            return "xlsx"
        if ext == ".xls":
            return "xls"
        if ext in (".csv", ".txt", ".tsv"):
            return "csv"
        if self.file_type == "xlsx":
            return "xlsx"
        if self.file_type == "csv":
            return "csv"
        # Magic bytes check for ZIP/XLSX vs OLE2/XLS
        if data_bytes[:4] == b"PK\x03\x04":
            return "xlsx"
        if data_bytes[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            return "xls"
        return "csv"

    def _decode_csv_text(self, data_bytes):
        encodings = []
        if self.encoding:
            encodings.append(self.encoding)
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            if enc not in encodings:
                encodings.append(enc)
        for enc in encodings:
            try:
                return data_bytes.decode(enc)
            except UnicodeDecodeError:
                continue
        return data_bytes.decode("utf-8", errors="replace")

    def _read_csv_rows(self, data_bytes):
        text = self._decode_csv_text(data_bytes)
        if not text.strip():
            return []
        delimiter = self.delimiter or ","
        if delimiter == "\\t":
            delimiter = "\t"
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        # Fallback auto-sniff if configured delimiter produced single-column lines on multi-column data
        non_empty = [r for r in rows if any(str(c).strip() for c in r)]
        if non_empty and max(len(r) for r in non_empty[:10]) == 1:
            sample = "\n".join(text.splitlines()[:15])
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                if dialect.delimiter != delimiter:
                    rows = list(csv.reader(io.StringIO(text), delimiter=dialect.delimiter))
            except csv.Error:
                pass
        return rows

    def _read_xlsx_rows(self, data_bytes):
        if openpyxl is None:
            raise UserError(
                _("openpyxl is required to import .xlsx bank statements.")
            )
        try:
            wb = openpyxl.load_workbook(
                io.BytesIO(data_bytes), read_only=True, data_only=True
            )
        except Exception as err:
            raise UserError(_("Could not read XLSX file: %s", err)) from err
        try:
            ws = wb.active
            rows = []
            for row in ws.iter_rows(values_only=True):
                rows.append(["" if v is None else v for v in row])
            return rows
        finally:
            wb.close()

    def _read_xls_rows(self, data_bytes):
        if xlrd is None:
            raise UserError(_("xlrd is required to import .xls bank statements."))
        try:
            wb = xlrd.open_workbook(file_contents=data_bytes)
        except Exception as err:
            raise UserError(_("Could not read XLS file: %s", err)) from err
        sheet = wb.sheet_by_index(0)
        rows = []
        for row_idx in range(sheet.nrows):
            row_vals = []
            for col_idx in range(sheet.ncols):
                cell = sheet.cell(row_idx, col_idx)
                val = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    val = xlrd.xldate_as_datetime(val, wb.datemode)
                row_vals.append("" if val is None else val)
            rows.append(row_vals)
        return rows

    def _read_raw_rows(self, filename, data_bytes):
        fmt = self._detect_format(filename, data_bytes)
        if fmt == "xlsx":
            return self._read_xlsx_rows(data_bytes)
        if fmt == "xls":
            return self._read_xls_rows(data_bytes)
        return self._read_csv_rows(data_bytes)

    # -------------------------------------------------------------------------
    # PARSING HELPERS
    # -------------------------------------------------------------------------

    @api.model
    def _normalize_header(self, val):
        text = str(val or "").strip().lower()
        text = re.sub(r"\s+", " ", text)
        return text

    @api.model
    def _resolve_column_index(self, headers, col_spec):
        """Resolve a column spec (comma-separated aliases or 1-based index) to 0-based index."""
        if not col_spec:
            return None
        spec_parts = [p.strip() for p in str(col_spec).split(",") if p.strip()]
        norm_headers = [self._normalize_header(h) for h in headers]

        for part in spec_parts:
            if part.isdigit():
                idx = int(part) - 1
                if 0 <= idx < len(headers):
                    return idx
                continue
            target = self._normalize_header(part)
            # 1. Exact match
            for idx, h in enumerate(norm_headers):
                if h == target:
                    return idx
            # 2. Prefix/contains match (e.g. "Withdrawals" matching "Withdrawals (SGD)")
            for idx, h in enumerate(norm_headers):
                if h and (h.startswith(target + " ") or h.startswith(target + "(") or target in h):
                    return idx
        return None

    def _detect_header_row(self, rows):
        """Return (header_row_idx, headers_list)."""
        if not self.has_header:
            start = max(0, self.skip_rows or 0)
            return start - 1, []

        if not self.auto_detect_header:
            idx = max(0, self.skip_rows or 0)
            if idx < len(rows):
                return idx, [str(c or "").strip() for c in rows[idx]]
            return 0, []

        best_idx = None
        best_score = 0
        scan_limit = min(len(rows), 25)
        for idx in range(scan_limit):
            row = rows[idx]
            if not any(str(c or "").strip() for c in row):
                continue
            headers = [str(c or "").strip() for c in row]
            score = self._score_headers(headers)
            if score > best_score:
                best_score = score
                best_idx = idx

        if best_idx is not None and best_score >= 2:
            return best_idx, [str(c or "").strip() for c in rows[best_idx]]

        fallback_idx = max(0, self.skip_rows or 0)
        if fallback_idx < len(rows):
            return fallback_idx, [str(c or "").strip() for c in rows[fallback_idx]]
        return 0, []

    def _score_column_spec(self, headers, col_spec, weight=2):
        if not col_spec:
            return 0
        spec_parts = [p.strip() for p in str(col_spec).split(",") if p.strip()]
        norm_headers = [self._normalize_header(h) for h in headers]
        for pos, part in enumerate(spec_parts):
            if part.isdigit():
                idx = int(part) - 1
                if 0 <= idx < len(headers):
                    return weight
                continue
            target = self._normalize_header(part)
            for h in norm_headers:
                if h == target:
                    return weight + (1 if pos == 0 else 0)
            for h in norm_headers:
                if h and (h.startswith(target + " ") or h.startswith(target + "(") or target in h):
                    return max(1, weight - 1)
        return 0

    def _score_headers(self, headers):
        """Score how well a row of headers matches this template's column specs."""
        score = 0
        score += self._score_column_spec(headers, self.date_column, weight=2)
        score += self._score_column_spec(headers, self.label_column, weight=2)
        if self.amount_mode == "debit_credit":
            score += self._score_column_spec(headers, self.debit_column, weight=2)
            score += self._score_column_spec(headers, self.credit_column, weight=2)
        else:
            score += self._score_column_spec(headers, self.amount_column, weight=2)
        for opt_col in (self.partner_column, self.ref_column, self.balance_column, self.unique_id_column):
            score += self._score_column_spec(headers, opt_col, weight=1)
        return score

    def matches_headers(self, headers):
        """Public wrapper returning match score for auto-template selection."""
        self.ensure_one()
        if not headers:
            return 0
        return self._score_headers(headers)

    def _parse_date(self, val):
        if val is None or val == "":
            return None
        if isinstance(val, datetime):
            return val.date()
        if isinstance(val, date):
            return val
        text = str(val).strip()
        if not text:
            return None

        formats = []
        if self.date_format:
            formats.append(self.date_format.strip())
        for fmt in FALLBACK_DATE_FORMATS:
            if fmt not in formats:
                formats.append(fmt)

        # Strip optional time portion if ISO datetime string
        candidate = text.split("T")[0].strip() if "T" in text else text
        for fmt in formats:
            try:
                return datetime.strptime(candidate, fmt).date()
            except ValueError:
                continue
        if " " in candidate:
            first_token = candidate.split(" ")[0]
            for fmt in formats:
                try:
                    return datetime.strptime(first_token, fmt).date()
                except ValueError:
                    continue
        return None

    def _parse_float(self, val):
        if val is None or val == "":
            return None
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
        text = str(val).strip()
        if not text or text in ("-", "--", "N/A", "n/a"):
            return None

        negative = False
        if text.startswith("(") and text.endswith(")"):
            negative = True
            text = text[1:-1].strip()
        text = CURRENCY_PREFIX_RE.sub("", text).strip()
        text = text.replace("\u00a0", "").replace(" ", "")

        thousands_sep = self.thousands_separator if self.thousands_separator is not None else ","
        decimal_sep = self.decimal_separator or "."
        if thousands_sep and thousands_sep != decimal_sep:
            text = text.replace(thousands_sep, "")
        if decimal_sep and decimal_sep != ".":
            text = text.replace(decimal_sep, ".")

        try:
            num = float(text)
            return -num if negative else num
        except ValueError:
            return None

    @staticmethod
    def _cell(row, idx):
        if idx is None or idx < 0 or idx >= len(row):
            return ""
        val = row[idx]
        return "" if val is None else val

    @staticmethod
    def _is_footer_row(row):
        joined = " ".join(str(c or "").strip().lower() for c in row if str(c or "").strip())
        if not joined:
            return True
        return any(kw in joined for kw in FOOTER_KEYWORDS)

    # -------------------------------------------------------------------------
    # MAIN PARSER ENTRYPOINT
    # -------------------------------------------------------------------------

    def extract_preview_data(self, filename, data_bytes, max_rows=10):
        """Return detected headers and sample rows for wizard preview."""
        self.ensure_one()
        rows = self._read_raw_rows(filename, data_bytes)
        header_idx, headers = self._detect_header_row(rows)
        data_rows = [
            r for r in rows[header_idx + 1 :] if any(str(c or "").strip() for c in r)
        ]
        if not headers and data_rows:
            headers = [f"Col {i + 1}" for i in range(len(data_rows[0]))]
        return {
            "header_row_index": header_idx,
            "headers": headers,
            "sample_rows": data_rows[:max_rows],
            "total_raw_rows": len(data_rows),
        }

    def parse_tabular_file(self, filename, data_bytes, journal=None):
        """Parse CSV/XLSX/XLS bytes into Odoo bank statement structure.

        :return: (currency_code, account_number, [statement_vals_dict])
        """
        self.ensure_one()
        rows = self._read_raw_rows(filename, data_bytes)
        if not rows:
            raise UserError(_("The uploaded file is empty."))

        header_idx, headers = self._detect_header_row(rows)
        data_start = header_idx + 1 if self.has_header else max(0, self.skip_rows or 0)
        data_rows = rows[data_start:]

        date_idx = self._resolve_column_index(headers, self.date_column)
        label_idx = self._resolve_column_index(headers, self.label_column)
        amount_idx = self._resolve_column_index(headers, self.amount_column)
        debit_idx = self._resolve_column_index(headers, self.debit_column)
        credit_idx = self._resolve_column_index(headers, self.credit_column)
        partner_idx = self._resolve_column_index(headers, self.partner_column)
        ref_idx = self._resolve_column_index(headers, self.ref_column)
        uid_idx = self._resolve_column_index(headers, self.unique_id_column)
        balance_idx = self._resolve_column_index(headers, self.balance_column)
        currency_idx = self._resolve_column_index(headers, self.currency_column)
        foreign_amount_idx = self._resolve_column_index(headers, self.foreign_amount_column)

        if date_idx is None:
            raise UserError(
                _("Could not locate Date column ('%s') in file headers: %s",
                  self.date_column, ", ".join(headers) or _("(none)"))
            )
        if self.amount_mode == "signed" and amount_idx is None:
            raise UserError(
                _("Could not locate Amount column ('%s') in file headers: %s",
                  self.amount_column, ", ".join(headers) or _("(none)"))
            )
        if self.amount_mode == "debit_credit" and debit_idx is None and credit_idx is None:
            raise UserError(
                _("Could not locate Debit ('%s') or Credit ('%s') columns in file headers: %s",
                  self.debit_column, self.credit_column, ", ".join(headers) or _("(none)"))
            )

        transactions = []
        occurrence_counter = {}
        balances = []

        for row in data_rows:
            if not any(str(c or "").strip() for c in row):
                continue

            tx_date = self._parse_date(self._cell(row, date_idx))
            if not tx_date:
                # Skip leading blank/subtitle rows or trailing footer summary rows
                if transactions or self._is_footer_row(row):
                    continue
                continue

            if self.amount_mode == "debit_credit":
                debit_val = self._parse_float(self._cell(row, debit_idx)) or 0.0
                credit_val = self._parse_float(self._cell(row, credit_idx)) or 0.0
                if debit_val == 0.0 and credit_val == 0.0:
                    # Skip zero-value summary or memo lines
                    raw_d = str(self._cell(row, debit_idx)).strip()
                    raw_c = str(self._cell(row, credit_idx)).strip()
                    if not raw_d and not raw_c:
                        continue
                # Credit (deposit) is positive, Debit (withdrawal) is negative;
                # if bank exported negative numbers in debit column, use abs().
                amount = abs(credit_val) - abs(debit_val)
            else:
                parsed_amt = self._parse_float(self._cell(row, amount_idx))
                if parsed_amt is None:
                    continue
                amount = parsed_amt

            if self.invert_sign:
                amount = -amount

            label = str(self._cell(row, label_idx) or "").strip()
            ref = str(self._cell(row, ref_idx) or "").strip()
            partner_name = str(self._cell(row, partner_idx) or "").strip()

            if not label:
                label = ref or partner_name or _("Bank Transaction")

            raw_uid = str(self._cell(row, uid_idx) or "").strip() if uid_idx is not None else ""
            if raw_uid:
                unique_id = raw_uid
            else:
                base_sig = f"{tx_date.isoformat()}|{amount:.4f}|{label}|{ref}|{partner_name}"
                occ = occurrence_counter.get(base_sig, 0) + 1
                occurrence_counter[base_sig] = occ
                digest = hashlib.sha256(f"{base_sig}#{occ}".encode("utf-8")).hexdigest()[:24]
                unique_id = f"hash:{digest}"

            line_vals = {
                "date": tx_date,
                "payment_ref": label,
                "ref": ref or False,
                "amount": amount,
                "partner_name": partner_name or False,
                "unique_import_id": unique_id,
            }

            if currency_idx is not None and foreign_amount_idx is not None:
                f_curr_code = str(self._cell(row, currency_idx) or "").strip().upper()
                f_amt = self._parse_float(self._cell(row, foreign_amount_idx))
                if f_curr_code and f_amt is not None:
                    f_curr = self.env["res.currency"].search(
                        [("name", "=", f_curr_code)], limit=1
                    )
                    journal_curr = (
                        (journal.currency_id or journal.company_id.currency_id)
                        if journal
                        else self.env.company.currency_id
                    )
                    if f_curr and f_curr != journal_curr:
                        line_vals["foreign_currency_id"] = f_curr.id
                        line_vals["amount_currency"] = -f_amt if self.invert_sign else f_amt

            bal_val = self._parse_float(self._cell(row, balance_idx)) if balance_idx is not None else None
            balances.append((tx_date, amount, bal_val))
            transactions.append(line_vals)

        if not transactions:
            raise UserError(
                _("No valid transactions were found in '%s'. Check the date format and column mapping.", filename)
            )

        stmt_vals = {
            "name": os.path.splitext(filename or _("Statement"))[0],
            "date": max(tx["date"] for tx in transactions),
            "transactions": transactions,
        }

        # Compute opening/closing balance if running balance column is populated
        valid_balances = [(d, amt, b) for d, amt, b in balances if b is not None]
        if valid_balances:
            first_date, first_amt, first_bal = valid_balances[0]
            last_date, last_amt, last_bal = valid_balances[-1]
            if first_date > last_date:
                # Descending order (newest row first, e.g., DBS/OCBC/UOB exports)
                stmt_vals["balance_end_real"] = first_bal
                stmt_vals["balance_start"] = last_bal - last_amt
            else:
                # Ascending order (oldest row first)
                stmt_vals["balance_start"] = first_bal - first_amt
                stmt_vals["balance_end_real"] = last_bal

        return None, None, [stmt_vals]
