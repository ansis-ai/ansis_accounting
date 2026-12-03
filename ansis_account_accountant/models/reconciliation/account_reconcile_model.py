# -*- coding: utf-8 -*-
import re

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.tools import html2plaintext


class AccountReconcileModel(models.Model):
    _inherit = "account.reconcile.model"

    @api.model
    def _match_text_condition(self, text, condition, param):
        if not condition:
            return True
        haystack = text or ""
        needle = param or ""
        if condition == "contains":
            return needle.lower() in haystack.lower()
        if condition == "not_contains":
            return needle.lower() not in haystack.lower()
        if condition == "match_regex":
            if not needle:
                return False
            try:
                return bool(re.search(needle, haystack, flags=re.IGNORECASE))
            except re.error:
                return False
        return True

    def _match_statement_line(self, st_line):
        """Return True if this reconcile model's conditions match st_line."""
        self.ensure_one()
        if self.match_journal_ids and st_line.journal_id not in self.match_journal_ids:
            return False

        amt = st_line.amount
        if self.match_nature == "amount_received" and amt <= 0:
            return False
        if self.match_nature == "amount_paid" and amt >= 0:
            return False

        abs_amt = abs(amt)
        if self.match_amount == "lower" and abs_amt >= self.match_amount_min:
            return False
        if self.match_amount == "greater" and abs_amt <= self.match_amount_min:
            return False
        if self.match_amount == "between" and not (
            self.match_amount_min <= abs_amt <= self.match_amount_max
        ):
            return False

        note_text = html2plaintext(st_line.narration or "")
        if not self._match_text_condition(
            st_line.payment_ref, self.match_label, self.match_label_param
        ):
            return False
        if not self._match_text_condition(
            note_text, self.match_note, self.match_note_param
        ):
            return False
        if not self._match_text_condition(
            st_line.transaction_type,
            self.match_transaction_type,
            self.match_transaction_type_param,
        ):
            return False

        partner = st_line.partner_id or self._resolve_partner_from_mapping(st_line)
        if self.match_partner:
            if not partner:
                return False
            if self.match_partner_ids and partner not in self.match_partner_ids:
                return False
            if self.match_partner_category_ids and not (
                partner.category_id & self.match_partner_category_ids
            ):
                return False

        return True

    def _resolve_partner_from_mapping(self, st_line):
        """Evaluate partner_mapping_line_ids regex rules against label/note."""
        self.ensure_one()
        note_text = html2plaintext(st_line.narration or "")
        label_text = st_line.payment_ref or ""
        for mapping in self.partner_mapping_line_ids:
            label_ok = True
            note_ok = True
            if mapping.payment_ref_regex:
                try:
                    label_ok = bool(
                        re.search(mapping.payment_ref_regex, label_text, re.IGNORECASE)
                    )
                except re.error:
                    label_ok = False
            if mapping.narration_regex:
                try:
                    note_ok = bool(
                        re.search(mapping.narration_regex, note_text, re.IGNORECASE)
                    )
                except re.error:
                    note_ok = False
            if label_ok and note_ok:
                return mapping.partner_id
        return self.env["res.partner"]

    def _extract_regex_amount(self, text, pattern):
        if not text or not pattern:
            return None
        try:
            match = re.search(pattern, text)
        except re.error:
            return None
        if not match:
            return None
        raw = match.group(1) if match.groups() else match.group(0)
        dec = self.decimal_separator or "."
        if dec != ".":
            raw = raw.replace(".", "").replace(dec, ".")
        else:
            raw = raw.replace(",", "")
        try:
            return float(raw)
        except ValueError:
            return None

    def _compute_writeoff_lines(self, st_line, target_balance, partner=None):
        """Build counterpart write-off line dicts from self.line_ids."""
        self.ensure_one()
        comp_curr = st_line.company_id.currency_id
        _liq, _susp, _other = st_line._seek_for_lines()
        # Liquidity balance has the same sign as st_line.amount; counterpart must sum to -liquidity_balance.
        st_line_bal = comp_curr.round(
            st_line.amount_currency
            if st_line.foreign_currency_id and st_line.currency_id == comp_curr
            else st_line.amount
        )
        # Use liquidity line balance directly if present for exact multi-currency accuracy
        if _liq:
            st_line_bal = sum(_liq.mapped("balance"))

        lines = []
        remaining = target_balance
        note_text = html2plaintext(st_line.narration or "")
        text_blob = f"{st_line.payment_ref or ''}\n{note_text}"

        for idx, rule_line in enumerate(self.line_ids):
            if not rule_line.account_id:
                continue
            is_last = idx == len(self.line_ids) - 1
            if rule_line.amount_type == "percentage":
                line_bal = comp_curr.round(remaining * (rule_line.amount / 100.0))
                if is_last and abs(rule_line.amount - 100.0) < 1e-6:
                    line_bal = comp_curr.round(remaining)
            elif rule_line.amount_type == "percentage_st_line":
                line_bal = comp_curr.round((-st_line_bal) * (rule_line.amount / 100.0))
            elif rule_line.amount_type == "fixed":
                # Fixed convention in Odoo: positive is credit (negative balance), negative is debit
                line_bal = comp_curr.round(-rule_line.amount)
            elif rule_line.amount_type == "regex":
                extracted = self._extract_regex_amount(text_blob, rule_line.amount_string)
                if extracted is None:
                    continue
                sign = -1 if target_balance < 0 else 1
                line_bal = comp_curr.round(sign * abs(extracted))
            else:
                continue

            if comp_curr.is_zero(line_bal):
                continue

            remaining = comp_curr.round(remaining - line_bal)
            lines.append(
                {
                    "kind": "manual",
                    "account_id": rule_line.account_id.id,
                    "partner_id": partner.id if partner else False,
                    "name": rule_line.label or st_line.payment_ref or self.name,
                    "balance": line_bal,
                    "tax_ids": rule_line.tax_ids.ids,
                    "force_tax_included": rule_line.force_tax_included,
                    "analytic_distribution": rule_line.analytic_distribution or False,
                }
            )
        return lines

    def _collect_search_tokens(self, st_line):
        tokens = []
        if self.match_text_location_label and st_line.payment_ref:
            tokens.extend(re.findall(r"[A-Za-z0-9][A-Za-z0-9\-/]{2,}", st_line.payment_ref))
        if self.match_text_location_reference and st_line.ref:
            tokens.extend(re.findall(r"[A-Za-z0-9][A-Za-z0-9\-/]{2,}", st_line.ref))
        if self.match_text_location_note and st_line.narration:
            tokens.extend(
                re.findall(
                    r"[A-Za-z0-9][A-Za-z0-9\-/]{2,}",
                    html2plaintext(st_line.narration),
                )
            )
        # Keep unique tokens longest-first so invoice numbers match before short prefixes
        seen = set()
        unique = []
        for tok in sorted(tokens, key=len, reverse=True):
            low = tok.lower()
            if low not in seen:
                seen.add(low)
                unique.append(tok)
        return unique[:10]

    def _is_within_tolerance(self, target_balance, matched_balance):
        """Check whether gap between target_balance and matched_balance is within tolerance."""
        self.ensure_one()
        diff = abs(target_balance - matched_balance)
        if diff < 1e-6:
            return True
        if not self.allow_payment_tolerance or not self.payment_tolerance_param:
            return False
        if self.payment_tolerance_type == "fixed_amount":
            return diff <= self.payment_tolerance_param + 1e-6
        base = abs(target_balance) or abs(matched_balance)
        if not base:
            return False
        pct = (diff / base) * 100.0
        return pct <= self.payment_tolerance_param + 1e-6

    def _match_invoices(self, st_line):
        """Match st_line against open posted receivable/payable journal items."""
        self.ensure_one()
        comp_curr = st_line.company_id.currency_id
        liq_lines, _susp, _other = st_line._seek_for_lines()
        liq_balance = (
            sum(liq_lines.mapped("balance"))
            if liq_lines
            else comp_curr.round(st_line.amount)
        )
        # Counterpart lines must sum to target_balance = -liq_balance.
        target_balance = comp_curr.round(-liq_balance)
        if comp_curr.is_zero(target_balance):
            return False

        partner = st_line.partner_id or self._resolve_partner_from_mapping(st_line)
        domain = [
            ("company_id", "=", st_line.company_id.id),
            ("parent_state", "=", "posted"),
            ("account_id.reconcile", "=", True),
            ("reconciled", "=", False),
            ("move_id", "!=", st_line.move_id.id),
            (
                "account_id.account_type",
                "in",
                ("asset_receivable", "liability_payable"),
            ),
        ]
        if self.past_months_limit:
            cutoff = (st_line.date or fields.Date.today()) - relativedelta(
                months=self.past_months_limit
            )
            domain.append(("date", ">=", cutoff))
        if partner:
            domain.append(("partner_id", "=", partner.id))
        if self.match_same_currency:
            st_curr = st_line.foreign_currency_id or st_line.currency_id or comp_curr
            domain.append(("currency_id", "=", st_curr.id))

        # Opposite sign to target_balance? Wait: an open customer invoice has
        # amount_residual > 0 (debit on AR), and a bank receipt has liq_balance > 0,
        # so target_balance < 0 (credit on AR). Thus candidate aml.amount_residual
        # has the SAME sign as -target_balance (= liq_balance).
        if target_balance < 0:
            domain.append(("amount_residual", ">", 0))
        else:
            domain.append(("amount_residual", "<", 0))

        order = "date asc, id asc" if self.matching_order == "old_first" else "date desc, id desc"
        candidates = self.env["account.move.line"].search(domain, order=order, limit=60)
        if not candidates:
            return False

        tokens = self._collect_search_tokens(st_line)

        def _token_score(aml):
            if not tokens:
                return 0
            text = " ".join(
                filter(None, [aml.move_id.name, aml.ref, aml.name, aml.move_id.payment_reference])
            ).lower()
            return sum(1 for t in tokens if t.lower() in text)

        if tokens:
            token_hits = candidates.filtered(lambda a: _token_score(a) > 0)
            if token_hits:
                candidates = token_hits

        if not partner and not tokens:
            # Avoid blind matching without either a partner or reference match
            return False

        # 1. Single exact or tolerance match first
        selected = self.env["account.move.line"]
        matched_bal = 0.0
        for aml in candidates:
            cand_counterpart = comp_curr.round(-aml.amount_residual)
            if comp_curr.is_zero(cand_counterpart - target_balance):
                selected = aml
                matched_bal = cand_counterpart
                break

        # 2. Greedy multi-invoice accumulation (e.g. batch payment covering multiple bills)
        if not selected:
            running = 0.0
            picked = self.env["account.move.line"]
            for aml in candidates:
                cand_counterpart = comp_curr.round(-aml.amount_residual)
                if abs(running + cand_counterpart) <= abs(target_balance) + 1e-6:
                    picked |= aml
                    running = comp_curr.round(running + cand_counterpart)
                    if comp_curr.is_zero(running - target_balance):
                        break
            if picked and self._is_within_tolerance(target_balance, running):
                selected = picked
                matched_bal = running
            elif candidates:
                # Try single tolerance match on best candidate
                best = candidates[0]
                cand_counterpart = comp_curr.round(-best.amount_residual)
                if self._is_within_tolerance(target_balance, cand_counterpart):
                    selected = best
                    matched_bal = cand_counterpart

        if not selected:
            return False

        counterparts = []
        for aml in selected:
            counterparts.append(
                {
                    "kind": "match",
                    "aml_id": aml.id,
                    "account_id": aml.account_id.id,
                    "partner_id": aml.partner_id.id or (partner.id if partner else False),
                    "name": f"{aml.move_id.name}: {aml.name or aml.move_id.ref or ''}".strip(": "),
                    "balance": comp_curr.round(-aml.amount_residual),
                    "currency_id": aml.currency_id.id,
                    "amount_currency": -aml.amount_residual_currency,
                    "tax_ids": [],
                    "analytic_distribution": False,
                }
            )

        residual_gap = comp_curr.round(target_balance - matched_bal)
        if not comp_curr.is_zero(residual_gap):
            if self.line_ids:
                writeoff_lines = self._compute_writeoff_lines(
                    st_line, residual_gap, partner=partner
                )
                counterparts.extend(writeoff_lines)
            else:
                # Cannot auto-balance gap without a tolerance write-off account
                return False

        resolved_partner = partner or selected.partner_id[:1]
        return {
            "model_id": self.id,
            "model_name": self.name,
            "rule_type": self.rule_type,
            "auto_reconcile": self.auto_reconcile,
            "to_check": self.to_check,
            "partner_id": resolved_partner.id if resolved_partner else False,
            "lines": counterparts,
        }

    def apply_to_statement_line(self, st_line):
        """Evaluate this model on st_line and return proposed counterpart lines or False."""
        self.ensure_one()
        if not self._match_statement_line(st_line):
            return False

        partner = st_line.partner_id or self._resolve_partner_from_mapping(st_line)
        if self.rule_type == "invoice_matching":
            return self._match_invoices(st_line)

        if self.rule_type in ("writeoff_button", "writeoff_suggestion"):
            liq_lines, _susp, _other = st_line._seek_for_lines()
            comp_curr = st_line.company_id.currency_id
            liq_bal = (
                sum(liq_lines.mapped("balance"))
                if liq_lines
                else comp_curr.round(st_line.amount)
            )
            target_balance = comp_curr.round(-liq_bal)
            lines = self._compute_writeoff_lines(
                st_line, target_balance, partner=partner
            )
            if not lines:
                return False
            return {
                "model_id": self.id,
                "model_name": self.name,
                "rule_type": self.rule_type,
                "auto_reconcile": self.auto_reconcile,
                "to_check": self.to_check,
                "partner_id": partner.id if partner else False,
                "lines": lines,
            }

        return False

    @api.model
    def find_best_rule_for_st_line(self, st_line):
        """Find first matching automatic rule (invoice_matching or writeoff_suggestion)."""
        models_rec = self.search(
            [
                ("active", "=", True),
                ("company_id", "=", st_line.company_id.id),
                ("rule_type", "in", ("invoice_matching", "writeoff_suggestion")),
            ],
            order="sequence asc, id asc",
        )
        for model in models_rec:
            proposal = model.apply_to_statement_line(st_line)
            if proposal:
                return proposal
        return False
