# -*- coding: utf-8 -*-
import re

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import html2plaintext

_NOISE_TOKENS = frozenset(
    {
        "sgd",
        "usd",
        "eur",
        "gbp",
        "myr",
        "aud",
        "jpy",
        "cny",
        "pte",
        "ltd",
        "inc",
        "llc",
        "sdn",
        "bhd",
        "corp",
        "other",
        "payment",
        "payments",
        "transfer",
        "fast",
        "ibft",
        "giro",
        "business",
        "expenses",
        "expense",
        "manual",
        "bank",
    }
)


class AnsisBankRecService(models.AbstractModel):
    _name = "ansis.bank.rec.service"
    _description = "ANSIS Bank Reconciliation Service"

    # -------------------------------------------------------------------------
    # MATCHING & NORMALIZATION HELPERS
    # -------------------------------------------------------------------------

    @api.model
    def _normalize_alnum(self, text):
        return re.sub(r"[^a-z0-9]", "", (text or "").lower())

    @api.model
    def _extract_ref_tokens(self, st_line):
        raw_parts = [st_line.payment_ref or "", st_line.ref or ""]
        candidates = []
        for text in raw_parts:
            if not text:
                continue
            candidates.extend(re.findall(r"[A-Za-z0-9]+(?:[/-][A-Za-z0-9]+)+", text))
            candidates.extend(re.findall(r"\b[A-Za-z]{2,8}(?:[\s/-]+\d{2,}){1,3}\b", text))
            candidates.extend(
                tok
                for tok in re.findall(r"[A-Za-z0-9]{5,}", text)
                if any(ch.isdigit() for ch in tok) and any(ch.isalpha() for ch in tok)
            )
        seen = set()
        tokens = []
        for raw in sorted(candidates, key=len, reverse=True):
            norm = self._normalize_alnum(raw)
            if len(norm) < 4 or norm in _NOISE_TOKENS or norm in seen:
                continue
            seen.add(norm)
            tokens.append(norm)
        return tokens[:20]

    def _get_match_base_domain(self, st_line):
        if hasattr(st_line, "_get_default_amls_matching_domain"):
            domain = list(st_line._get_default_amls_matching_domain())
        else:
            domain = [
                ("display_type", "not in", ("line_section", "line_note")),
                ("company_id", "=", st_line.company_id.id),
                ("parent_state", "=", "posted"),
                ("account_id.reconcile", "=", True),
                ("reconciled", "=", False),
            ]
        domain.extend(
            [
                ("move_id", "!=", st_line.move_id.id),
                ("statement_line_id", "=", False),
            ]
        )
        return domain

    def _infer_partner_ids(self, st_line, st_blob_alnum):
        if st_line.partner_id:
            return [st_line.partner_id.id]
        if not st_blob_alnum:
            return []
        raw_words = [
            w for w in re.findall(r"[A-Za-z]{4,}", st_line.payment_ref or "") if w.lower() not in _NOISE_TOKENS
        ]
        if not raw_words:
            return []
        word_domain = ["|"] * (len(raw_words[:5]) - 1) + [("name", "ilike", w) for w in raw_words[:5]]
        partners = self.env["res.partner"].search(word_domain, limit=30)
        matched_ids = []
        for partner in partners:
            p_alnum = self._normalize_alnum(partner.name)
            if len(p_alnum) >= 4 and p_alnum in st_blob_alnum:
                matched_ids.append(partner.id)
        return matched_ids

    def _score_candidate(self, aml, st_line, liq_balance, journal_curr, comp_curr, st_blob_alnum, ref_tokens):
        if aml.payment_id:
            match_kind = "payment"
            type_tier = 0
        elif aml.move_id.move_type in ("out_invoice", "out_refund"):
            match_kind = "invoice"
            type_tier = 1 if liq_balance >= 0 else 2
        elif aml.move_id.move_type in ("in_invoice", "in_refund"):
            match_kind = "bill"
            type_tier = 1 if liq_balance < 0 else 2
        else:
            match_kind = "entry"
            type_tier = 3

        expected_sign_match = (aml.amount_residual * liq_balance) > 0
        exact_amount_match = comp_curr.is_zero(aml.amount_residual - liq_balance) or (
            aml.currency_id == journal_curr and journal_curr.is_zero(aml.amount_residual_currency - st_line.amount)
        )

        partner_match = bool(st_line.partner_id and aml.partner_id == st_line.partner_id)
        if not partner_match and aml.partner_id and st_blob_alnum:
            p_alnum = self._normalize_alnum(aml.partner_id.name)
            if len(p_alnum) >= 4 and p_alnum in st_blob_alnum:
                partner_match = True

        ref_match = False
        if ref_tokens:
            cand_blob = self._normalize_alnum(
                " ".join(
                    filter(
                        None,
                        [aml.move_id.name, aml.name, aml.ref, aml.move_id.payment_reference],
                    )
                )
            )
            ref_match = any(tok in cand_blob for tok in ref_tokens)

        date_dist = abs((st_line.date - aml.date).days) if (st_line.date and aml.date) else 99999
        sort_key = (
            not (exact_amount_match and (partner_match or ref_match)),
            type_tier,
            not exact_amount_match,
            not expected_sign_match,
            not partner_match,
            not ref_match,
            date_dist,
            -aml.id,
        )
        item = {
            "aml_id": aml.id,
            "move_id": aml.move_id.id,
            "move_name": aml.move_id.name or "",
            "date": aml.date.isoformat() if aml.date else "",
            "date_maturity": aml.date_maturity.isoformat() if aml.date_maturity else "",
            "partner_id": aml.partner_id.id or False,
            "partner_name": aml.partner_id.name or "",
            "account_id": aml.account_id.id,
            "account_name": aml.account_id.display_name,
            "name": aml.name or aml.ref or aml.move_id.name or "",
            "ref": aml.ref or "",
            "amount_residual": aml.amount_residual,
            "suggested_counterpart_balance": comp_curr.round(-aml.amount_residual),
            "currency_id": aml.currency_id.id,
            "currency_symbol": aml.currency_id.symbol or comp_curr.symbol,
            "amount_residual_currency": aml.amount_residual_currency,
            "match_kind": match_kind,
            "exact_amount_match": exact_amount_match,
            "expected_sign_match": expected_sign_match,
            "partner_match": partner_match,
            "ref_match": ref_match,
        }
        return sort_key, item

    def _build_smart_match_suggestion(self, st_line, candidates, liq_balance):
        if not candidates:
            return False
        expected_doc_kind = "invoice" if liq_balance >= 0 else "bill"
        strong = [
            c for c in candidates if c.get("exact_amount_match") and (c.get("partner_match") or c.get("ref_match"))
        ]
        if not strong:
            return False

        best = next((c for c in strong if c.get("match_kind") == "payment"), None)
        if best:
            label = _("Smart Match: Partner Payment")
        else:
            best = next((c for c in strong if c.get("match_kind") == expected_doc_kind), None)
            if not best:
                return False
            label = (
                _("Smart Match: Customer Invoice") if expected_doc_kind == "invoice" else _("Smart Match: Vendor Bill")
            )

        line_name = f"{best['move_name']}: {best['name']}".strip(": ")
        proposed = self._enrich_proposed_lines(
            [
                {
                    "kind": "match",
                    "aml_id": best["aml_id"],
                    "account_id": best["account_id"],
                    "partner_id": best["partner_id"],
                    "name": line_name,
                    "balance": best["suggested_counterpart_balance"],
                    "tax_ids": [],
                    "analytic_distribution": False,
                }
            ]
        )
        return {
            "model_id": False,
            "model_name": label,
            "rule_type": "smart_match",
            "auto_reconcile": False,
            "to_check": False,
            "partner_id": best["partner_id"] or st_line.partner_id.id or False,
            "lines": proposed,
        }

    # -------------------------------------------------------------------------
    # SERIALIZATION HELPERS
    # -------------------------------------------------------------------------

    def _enrich_proposed_lines(self, lines):
        Account = self.env["account.account"]
        Tax = self.env["account.tax"]
        Partner = self.env["res.partner"]
        enriched = []
        for item in lines:
            acc = Account.browse(item.get("account_id")) if item.get("account_id") else Account
            taxes = Tax.browse(item.get("tax_ids") or [])
            partner = Partner.browse(item.get("partner_id")) if item.get("partner_id") else Partner
            enriched.append(
                {
                    **item,
                    "account_name": acc.display_name if acc else "",
                    "tax_names": taxes.mapped("name"),
                    "partner_name": partner.name if partner else "",
                }
            )
        return enriched

    def _serialize_statement_line(self, st_line, include_suggestion=True):
        comp_curr = st_line.company_id.currency_id
        journal_curr = st_line.currency_id or comp_curr
        suggestion = False
        if include_suggestion and not st_line.is_reconciled:
            proposal = self.env["account.reconcile.model"].find_best_rule_for_st_line(st_line)
            if proposal:
                proposal["lines"] = self._enrich_proposed_lines(proposal["lines"])
                suggestion = proposal
        return {
            "id": st_line.id,
            "date": st_line.date.isoformat() if st_line.date else "",
            "payment_ref": st_line.payment_ref or "",
            "ref": st_line.ref or "",
            "partner_id": st_line.partner_id.id or False,
            "partner_name": st_line.partner_id.name or st_line.partner_name or "",
            "amount": st_line.amount,
            "currency_id": journal_curr.id,
            "currency_symbol": journal_curr.symbol,
            "decimal_places": journal_curr.decimal_places,
            "running_balance": st_line.running_balance,
            "is_reconciled": st_line.is_reconciled,
            "checked": bool(st_line.move_id.checked),
            "statement_id": st_line.statement_id.id or False,
            "statement_name": st_line.statement_id.name or _("Unassigned Statement"),
            "statement_valid": st_line.statement_valid,
            "transaction_type": st_line.transaction_type or "",
            "suggestion": suggestion,
        }

    # -------------------------------------------------------------------------
    # WORKSPACE QUERIES
    # -------------------------------------------------------------------------

    @api.model
    def get_workspace_data(self, journal_id, filters=None, limit=80, offset=0):
        journal = self.env["account.journal"].browse(journal_id).exists()
        if not journal:
            raise UserError(_("Bank journal not found."))

        filters = filters or {}
        status = filters.get("status", "unreconciled")
        search = (filters.get("search") or "").strip()
        statement_id = filters.get("statement_id")
        focus_line_id = filters.get("focus_line_id")

        domain = [
            ("journal_id", "=", journal.id),
            ("move_id.state", "=", "posted"),
        ]
        active_stmt = self.env["account.bank.statement"]
        if statement_id:
            domain.append(("statement_id", "=", int(statement_id)))
            active_stmt = self.env["account.bank.statement"].browse(int(statement_id)).exists()
        if status == "unreconciled":
            domain.append(("is_reconciled", "=", False))
        elif status == "reconciled":
            domain.append(("is_reconciled", "=", True))
        elif status == "to_check":
            domain.append(("move_id.checked", "=", False))

        if search:
            domain += [
                "|",
                "|",
                ("payment_ref", "ilike", search),
                ("ref", "ilike", search),
                ("partner_id.name", "ilike", search),
            ]

        StatementLine = self.env["account.bank.statement.line"]
        total_count = StatementLine.search_count(domain)
        st_lines = StatementLine.search(
            domain,
            order="internal_index desc, id desc",
            limit=limit,
            offset=offset,
        )
        if focus_line_id and int(focus_line_id) not in st_lines.ids:
            focus_line = StatementLine.browse(int(focus_line_id)).exists()
            if focus_line and focus_line.journal_id == journal and focus_line.move_id.state == "posted":
                st_lines = focus_line | st_lines

        unreconciled_count = StatementLine.search_count(
            [
                ("journal_id", "=", journal.id),
                ("move_id.state", "=", "posted"),
                ("is_reconciled", "=", False),
            ]
        )

        comp_curr = journal.company_id.currency_id
        journal_curr = journal.currency_id or comp_curr

        reconcile_models = self.env["account.reconcile.model"].search(
            [
                ("active", "=", True),
                ("company_id", "=", journal.company_id.id),
                ("rule_type", "=", "writeoff_button"),
                "|",
                ("match_journal_ids", "=", False),
                ("match_journal_ids", "in", [journal.id]),
            ],
            order="sequence asc, id asc",
        )

        accounts = self.env["account.account"].search(
            [
                ("company_ids", "parent_of", journal.company_id.id),
                ("deprecated", "=", False),
                ("account_type", "!=", "off_balance"),
            ],
            order="code asc, name asc",
            limit=300,
        )
        taxes = self.env["account.tax"].search(
            [
                ("company_id", "=", journal.company_id.id),
                ("active", "=", True),
                ("type_tax_use", "in", ("sale", "purchase")),
            ],
            order="sequence asc, name asc",
        )

        return {
            "journal": {
                "id": journal.id,
                "name": journal.name,
                "type": journal.type,
                "company_id": journal.company_id.id,
                "currency_id": journal_curr.id,
                "currency_symbol": journal_curr.symbol,
                "currency_position": journal_curr.position,
                "decimal_places": journal_curr.decimal_places,
                "company_currency_symbol": comp_curr.symbol,
                "company_decimal_places": comp_curr.decimal_places,
                "current_balance": journal.current_statement_balance,
                "last_statement_balance": journal.last_statement_id.balance_end_real
                if journal.last_statement_id
                else 0.0,
                "has_last_statement": bool(journal.last_statement_id),
                "number_to_reconcile": unreconciled_count,
                "active_statement_id": active_stmt.id if active_stmt else False,
                "active_statement_name": active_stmt.name if active_stmt else "",
            },
            "lines": [self._serialize_statement_line(l) for l in st_lines],
            "total_count": total_count,
            "reconcile_models": [{"id": m.id, "name": m.name, "rule_type": m.rule_type} for m in reconcile_models],
            "accounts": [
                {
                    "id": a.id,
                    "code": a.code,
                    "name": a.name,
                    "display_name": a.display_name,
                    "account_type": a.account_type,
                }
                for a in accounts
            ],
            "taxes": [{"id": t.id, "name": t.name, "amount": t.amount, "amount_type": t.amount_type} for t in taxes],
        }

    def _serialize_attachments_for_st_line(self, st_line):
        attachments = (st_line.move_id.attachment_ids | st_line.statement_id.attachment_ids).filtered(
            lambda a: (
                (a.mimetype or "").startswith(("application/pdf", "image/"))
                or (a.name or "").lower().endswith((".pdf", ".png", ".jpg", ".jpeg", ".webp"))
            )
        )
        return [
            {
                "id": att.id,
                "name": att.name or f"Document {att.id}",
                "mimetype": att.mimetype or "application/pdf",
                "is_pdf": "pdf" in (att.mimetype or "").lower() or (att.name or "").lower().endswith(".pdf"),
                "url": f"/web/content/{att.id}",
            }
            for att in attachments
        ]

    @api.model
    def get_line_detail(self, st_line_id):
        st_line = self.env["account.bank.statement.line"].browse(st_line_id).exists()
        if not st_line:
            raise UserError(_("Bank statement line not found."))

        liq_lines, susp_lines, other_lines = st_line._seek_for_lines()
        comp_curr = st_line.company_id.currency_id
        liq_balance = sum(liq_lines.mapped("balance")) if liq_lines else comp_curr.round(st_line.amount)
        liq_account = liq_lines[:1].account_id or st_line.journal_id.default_account_id
        susp_account = susp_lines[:1].account_id or st_line.journal_id.suspense_account_id

        counterpart_lines = []
        if st_line.is_reconciled:
            for line in other_lines:
                matched_amls = line._all_reconciled_lines() - line
                counterpart_lines.append(
                    {
                        "kind": "match" if matched_amls else "manual",
                        "aml_id": matched_amls[:1].id if matched_amls else False,
                        "account_id": line.account_id.id,
                        "account_name": line.account_id.display_name,
                        "partner_id": line.partner_id.id or False,
                        "partner_name": line.partner_id.name or "",
                        "name": line.name or "",
                        "balance": line.balance,
                        "tax_ids": line.tax_ids.ids,
                        "tax_names": line.tax_ids.mapped("name"),
                        "analytic_distribution": line.analytic_distribution or False,
                    }
                )

        messages = [
            {
                "id": msg.id,
                "author": msg.author_id.name or _("System"),
                "date": msg.date.strftime("%Y-%m-%d %H:%M") if msg.date else "",
                "body": html2plaintext(msg.body or ""),
            }
            for msg in st_line.move_id.message_ids.filtered(
                lambda m: m.message_type in ("comment", "notification") and m.body
            )[:15]
        ]

        summary = self._serialize_statement_line(st_line, include_suggestion=True)
        match_page = self.search_match_entries_paginated(st_line.id, limit=20, offset=0)
        if not st_line.is_reconciled and not summary.get("suggestion"):
            smart_sugg = self._build_smart_match_suggestion(st_line, match_page["items"], liq_balance)
            if smart_sugg:
                summary["suggestion"] = smart_sugg

        return {
            "line": summary,
            "liquidity_balance": liq_balance,
            "liquidity_account_id": liq_account.id or False,
            "liquidity_account_name": liq_account.display_name if liq_account else _("Bank Account"),
            "suspense_account_id": susp_account.id or False,
            "suspense_account_name": susp_account.display_name if susp_account else _("Bank Suspense Account"),
            "target_counterpart_balance": comp_curr.round(-liq_balance),
            "suspense_balance": sum(susp_lines.mapped("balance")),
            "counterpart_lines": counterpart_lines,
            "match_candidates": match_page["items"],
            "match_candidates_total": match_page["total_count"],
            "match_candidates_limit": match_page["limit"],
            "match_candidates_offset": match_page["offset"],
            "messages": messages,
            "attachments": self._serialize_attachments_for_st_line(st_line),
            "move_id": st_line.move_id.id,
            "move_name": st_line.move_id.name,
        }

    @api.model
    def search_match_entries_paginated(self, st_line_id, query="", filter_mode="all", limit=20, offset=0):
        st_line = self.env["account.bank.statement.line"].browse(st_line_id).exists()
        if not st_line:
            raise UserError(_("Bank statement line not found."))

        limit = max(1, min(int(limit or 20), 200))
        offset = max(0, int(offset or 0))
        comp_curr = st_line.company_id.currency_id
        journal_curr = st_line.foreign_currency_id or st_line.currency_id or comp_curr
        liq_lines, _susp, _other = st_line._seek_for_lines()
        liq_balance = sum(liq_lines.mapped("balance")) if liq_lines else comp_curr.round(st_line.amount)
        st_blob_alnum = self._normalize_alnum(f"{st_line.payment_ref or ''} {st_line.partner_name or ''}")
        ref_tokens = self._extract_ref_tokens(st_line)

        domain = self._get_match_base_domain(st_line)
        if filter_mode == "payment":
            domain.append(("payment_id", "!=", False))
        elif filter_mode == "receivable":
            domain.append(("account_id.account_type", "=", "asset_receivable"))
        elif filter_mode == "payable":
            domain.append(("account_id.account_type", "=", "liability_payable"))
        elif filter_mode == "partner":
            partner_ids = self._infer_partner_ids(st_line, st_blob_alnum)
            if not partner_ids:
                return {"items": [], "total_count": 0, "limit": limit, "offset": offset}
            domain.append(("partner_id", "in", partner_ids))

        q = (query or "").strip()
        if q:
            domain += [
                "|",
                "|",
                "|",
                "|",
                ("move_id.name", "ilike", q),
                ("partner_id.name", "ilike", q),
                ("name", "ilike", q),
                ("ref", "ilike", q),
                ("move_id.payment_reference", "ilike", q),
            ]

        Aml = self.env["account.move.line"]
        total_count = Aml.search_count(domain)
        if total_count == 0 or offset >= total_count:
            return {"items": [], "total_count": total_count, "limit": limit, "offset": offset}

        if total_count <= 500:
            amls = Aml.search(domain, order="date desc, id desc")
        else:
            pool = Aml
            eps = 10 ** (-comp_curr.decimal_places)
            pool |= Aml.search(
                domain + [("amount_residual", ">=", liq_balance - eps), ("amount_residual", "<=", liq_balance + eps)],
                order="date desc, id desc",
                limit=200,
            )
            pool |= Aml.search(domain + [("payment_id", "!=", False)], order="date desc, id desc", limit=150)
            if st_line.partner_id:
                pool |= Aml.search(
                    domain + [("partner_id", "=", st_line.partner_id.id)],
                    order="date desc, id desc",
                    limit=200,
                )
            pool |= Aml.search(domain, order="date desc, id desc", limit=max(300, offset + limit))
            amls = pool

        scored = [
            self._score_candidate(aml, st_line, liq_balance, journal_curr, comp_curr, st_blob_alnum, ref_tokens)
            for aml in amls
        ]
        scored.sort(key=lambda pair: pair[0])
        page_items = [pair[1] for pair in scored[offset : offset + limit]]
        return {
            "items": page_items,
            "total_count": total_count,
            "limit": limit,
            "offset": offset,
        }

    @api.model
    def search_match_entries(self, st_line_id, query="", filter_mode="all", limit=20, offset=0):
        return self.search_match_entries_paginated(
            st_line_id,
            query=query,
            filter_mode=filter_mode,
            limit=limit,
            offset=offset,
        )["items"]

    @api.model
    def apply_reconcile_model(self, st_line_id, model_id):
        st_line = self.env["account.bank.statement.line"].browse(st_line_id).exists()
        model = self.env["account.reconcile.model"].browse(model_id).exists()
        if not st_line or not model:
            raise UserError(_("Statement line or reconciliation model not found."))

        proposal = model.apply_to_statement_line(st_line)
        if not proposal:
            return {"matched": False, "lines": []}
        proposal["lines"] = self._enrich_proposed_lines(proposal["lines"])
        return {"matched": True, **proposal}

    # -------------------------------------------------------------------------
    # RECONCILIATION EXECUTION & ACTIONS
    # -------------------------------------------------------------------------

    def _expand_tax_lines(self, st_line, spec, comp_curr):
        """Return move line dicts for a manual/write-off counterpart line with optional taxes."""
        Account = self.env["account.account"]
        Tax = self.env["account.tax"]
        account = Account.browse(spec["account_id"]).exists()
        if not account:
            raise UserError(_("Invalid account on counterpart line."))

        balance = comp_curr.round(float(spec.get("balance") or 0.0))
        partner_id = spec.get("partner_id") or st_line.partner_id.id or False
        label = spec.get("name") or st_line.payment_ref or account.name
        analytic = spec.get("analytic_distribution") or False
        tax_ids = spec.get("tax_ids") or []

        if not tax_ids:
            return [
                {
                    "name": label,
                    "account_id": account.id,
                    "partner_id": partner_id,
                    "debit": balance if balance > 0 else 0.0,
                    "credit": -balance if balance < 0 else 0.0,
                    "balance": balance,
                    "analytic_distribution": analytic,
                }
            ]

        taxes = Tax.browse(tax_ids).exists()
        sign = 1 if balance >= 0 else -1
        tax_res = taxes.with_context(force_price_include=True).compute_all(
            abs(balance),
            currency=comp_curr,
            quantity=1.0,
        )
        tax_lines = []
        running_tax_bal = 0.0
        for tax_item in tax_res["taxes"]:
            t_bal = comp_curr.round(sign * tax_item["amount"])
            running_tax_bal += t_bal
            t_acc_id = tax_item.get("account_id") or account.id
            tax_lines.append(
                {
                    "name": tax_item.get("name") or label,
                    "account_id": t_acc_id,
                    "partner_id": partner_id,
                    "debit": t_bal if t_bal > 0 else 0.0,
                    "credit": -t_bal if t_bal < 0 else 0.0,
                    "balance": t_bal,
                    "tax_repartition_line_id": tax_item.get("tax_repartition_line_id"),
                    "tax_tag_ids": [Command.set(tax_item.get("tag_ids", []))],
                }
            )

        base_bal = comp_curr.round(balance - running_tax_bal)
        base_line = {
            "name": label,
            "account_id": account.id,
            "partner_id": partner_id,
            "debit": base_bal if base_bal > 0 else 0.0,
            "credit": -base_bal if base_bal < 0 else 0.0,
            "balance": base_bal,
            "tax_ids": [Command.set(taxes.ids)],
            "analytic_distribution": analytic,
        }
        return [base_line] + tax_lines

    @api.model
    def validate_reconciliation(self, st_line_id, counterpart_lines, partner_id=False, to_check=False):
        st_line = self.env["account.bank.statement.line"].browse(st_line_id).exists()
        if not st_line:
            raise UserError(_("Bank statement line not found."))
        if not counterpart_lines:
            raise UserError(_("Add at least one counterpart line before validating."))

        comp_curr = st_line.company_id.currency_id
        liq_lines, susp_lines, other_lines = st_line._seek_for_lines()
        if not liq_lines:
            raise UserError(_("Statement line has no liquidity line on its journal entry."))

        liq_balance = comp_curr.round(sum(liq_lines.mapped("balance")))
        target_counterpart_balance = comp_curr.round(-liq_balance)

        total_counterpart = comp_curr.round(sum(float(item.get("balance") or 0.0) for item in counterpart_lines))
        if not comp_curr.is_zero(total_counterpart - target_counterpart_balance):
            raise UserError(
                _(
                    "Counterpart lines must balance the statement line (expected %(expected).2f, got %(got).2f).",
                    expected=target_counterpart_balance,
                    got=total_counterpart,
                )
            )

        # Undo any existing partial/full reconciliation before rewriting counterpart lines
        if st_line.is_reconciled:
            st_line.line_ids.remove_move_reconcile()

        move = st_line.move_id
        if move.state == "posted":
            move.button_draft()

        line_commands = [Command.delete(l.id) for l in (susp_lines | other_lines)]

        # Track created match lines by unique sequence + excluding original liquidity lines.
        kept_line_ids = set(liq_lines.ids)
        match_pairs = []
        Aml = self.env["account.move.line"]

        for idx, spec in enumerate(counterpart_lines):
            seq = 100 + idx
            aml_id = spec.get("aml_id")
            if aml_id:
                target_aml = Aml.browse(aml_id).exists()
                if not target_aml or target_aml.reconciled:
                    raise UserError(_("Selected journal item is missing or already reconciled."))
                bal = comp_curr.round(float(spec.get("balance") or 0.0))
                aml_curr = target_aml.currency_id or comp_curr
                if aml_curr != comp_curr and spec.get("amount_currency") is not None:
                    amt_curr = aml_curr.round(float(spec["amount_currency"]))
                elif aml_curr != comp_curr:
                    amt_curr = comp_curr._convert(bal, aml_curr, st_line.company_id, st_line.date)
                else:
                    amt_curr = bal
                vals = {
                    "sequence": seq,
                    "name": spec.get("name") or target_aml.name or st_line.payment_ref,
                    "account_id": target_aml.account_id.id,
                    "partner_id": target_aml.partner_id.id or partner_id or st_line.partner_id.id or False,
                    "currency_id": aml_curr.id,
                    "amount_currency": amt_curr,
                    "debit": bal if bal > 0 else 0.0,
                    "credit": -bal if bal < 0 else 0.0,
                    "balance": bal,
                }
                line_commands.append(Command.create(vals))
                match_pairs.append((seq, target_aml))
            else:
                for m_vals in self._expand_tax_lines(st_line, spec, comp_curr):
                    m_vals["sequence"] = seq
                    line_commands.append(Command.create(m_vals))

        move_write_vals = {
            "checked": not bool(to_check),
            "line_ids": line_commands,
        }
        if partner_id:
            move_write_vals["partner_id"] = partner_id

        move.with_context(
            skip_account_move_synchronization=True,
            force_delete=True,
        ).write(move_write_vals)

        if partner_id and st_line.partner_id.id != partner_id:
            st_line.with_context(skip_account_move_synchronization=True).write({"partner_id": partner_id})

        move.action_post()

        for seq, target_aml in match_pairs:
            new_line = move.line_ids.filtered(
                lambda l, s=seq, acc=target_aml.account_id: (
                    l.id not in kept_line_ids and l.sequence == s and l.account_id == acc and not l.reconciled
                )
            )[:1]
            if new_line:
                (new_line + target_aml).reconcile()

        return self.get_line_detail(st_line.id)

    @api.model
    def reset_reconciliation(self, st_line_id):
        st_line = self.env["account.bank.statement.line"].browse(st_line_id).exists()
        if not st_line:
            raise UserError(_("Bank statement line not found."))
        st_line.action_undo_reconciliation()
        return self.get_line_detail(st_line.id)

    @api.model
    def toggle_to_check(self, st_line_id):
        st_line = self.env["account.bank.statement.line"].browse(st_line_id).exists()
        if not st_line:
            raise UserError(_("Bank statement line not found."))
        new_checked = not bool(st_line.move_id.checked)
        st_line.move_id.with_context(skip_account_move_synchronization=True).write({"checked": new_checked})
        return {"checked": new_checked}

    @api.model
    def post_chatter_note(self, st_line_id, body):
        st_line = self.env["account.bank.statement.line"].browse(st_line_id).exists()
        if not st_line:
            raise UserError(_("Bank statement line not found."))
        text = (body or "").strip()
        if not text:
            raise UserError(_("Note body cannot be empty."))
        st_line.move_id.message_post(
            body=text,
            message_type="comment",
            subtype_xmlid="mail.mt_note",
        )
        return self.get_line_detail(st_line.id)["messages"]

    @api.model
    def create_statement_line(self, journal_id, vals):
        journal = self.env["account.journal"].browse(journal_id).exists()
        if not journal or journal.type not in ("bank", "cash", "credit"):
            raise UserError(_("Valid bank/cash/credit journal is required."))
        create_vals = {
            "journal_id": journal.id,
            "date": vals.get("date") or fields.Date.context_today(self),
            "payment_ref": (vals.get("payment_ref") or "").strip() or _("Manual Transaction"),
            "amount": float(vals.get("amount") or 0.0),
        }
        if vals.get("partner_id"):
            create_vals["partner_id"] = int(vals["partner_id"])
        if vals.get("ref"):
            create_vals["ref"] = vals["ref"]
        st_line = self.env["account.bank.statement.line"].create(create_vals)
        return self._serialize_statement_line(st_line)

    @api.model
    def bulk_apply_model_and_validate(self, st_line_ids, model_id):
        model = self.env["account.reconcile.model"].browse(model_id).exists()
        if not model:
            raise UserError(_("Reconciliation model not found."))
        st_lines = self.env["account.bank.statement.line"].browse(st_line_ids).exists()

        validated_ids = []
        skipped_ids = []
        errors = []

        for st_line in st_lines:
            if st_line.is_reconciled:
                skipped_ids.append(st_line.id)
                continue
            proposal = model.apply_to_statement_line(st_line)
            if not proposal or not proposal.get("lines"):
                skipped_ids.append(st_line.id)
                continue
            try:
                self.validate_reconciliation(
                    st_line.id,
                    proposal["lines"],
                    partner_id=proposal.get("partner_id") or False,
                    to_check=proposal.get("to_check", False),
                )
                validated_ids.append(st_line.id)
            except Exception as err:
                errors.append({"id": st_line.id, "error": str(err)})

        return {
            "validated_ids": validated_ids,
            "skipped_ids": skipped_ids,
            "errors": errors,
        }

    @api.model
    def bulk_auto_validate_suggestions(self, journal_id, st_line_ids=None, only_auto=False):
        domain = [
            ("journal_id", "=", journal_id),
            ("move_id.state", "=", "posted"),
            ("is_reconciled", "=", False),
        ]
        if st_line_ids:
            domain.append(("id", "in", list(st_line_ids)))
        st_lines = self.env["account.bank.statement.line"].search(domain)

        validated_ids = []
        skipped_ids = []
        errors = []
        ReconcileModel = self.env["account.reconcile.model"]

        for st_line in st_lines:
            proposal = ReconcileModel.find_best_rule_for_st_line(st_line)
            if not proposal or not proposal.get("lines"):
                skipped_ids.append(st_line.id)
                continue
            if only_auto and not proposal.get("auto_reconcile"):
                skipped_ids.append(st_line.id)
                continue
            try:
                self.validate_reconciliation(
                    st_line.id,
                    proposal["lines"],
                    partner_id=proposal.get("partner_id") or False,
                    to_check=proposal.get("to_check", False),
                )
                validated_ids.append(st_line.id)
            except Exception as err:
                errors.append({"id": st_line.id, "error": str(err)})

        return {
            "validated_ids": validated_ids,
            "skipped_ids": skipped_ids,
            "errors": errors,
        }
