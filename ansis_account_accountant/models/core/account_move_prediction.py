# -*- coding: utf-8 -*-
import re

from odoo import api, models


def _tokenize_label(text):
    return {t for t in re.findall(r"[a-z0-9]{3,}", (text or "").lower())}


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    def _predict_account_from_history(self):
        """Predict an expense/income account from historical posted vendor bills/invoices."""
        self.ensure_one()
        move = self.move_id
        if not move or move.move_type not in ("in_invoice", "in_refund", "out_invoice", "out_refund"):
            return False

        label_text = (self.name or "").strip().lower()
        target_tokens = _tokenize_label(label_text)
        if not target_tokens and not move.partner_id:
            return False

        hist_lines = self.env["account.move.line"].search(
            [
                ("company_id", "=", move.company_id.id),
                ("parent_state", "=", "posted"),
                ("move_id.move_type", "=", move.move_type),
                ("display_type", "=", "product"),
                ("account_id.account_type", "not in", ("asset_receivable", "liability_payable", "off_balance")),
            ],
            order="date desc, id desc",
            limit=200,
        )
        if not hist_lines:
            return False

        scores = {}
        account_objs = {}
        partner_id = move.partner_id.id
        for line in hist_lines:
            if not line.account_id or line.account_id.deprecated:
                continue
            hist_text = (line.name or "").strip().lower()
            hist_tokens = _tokenize_label(hist_text)

            sim = 0.0
            if label_text and hist_text == label_text:
                sim = 1.0
            elif target_tokens and hist_tokens:
                inter = len(target_tokens & hist_tokens)
                union = len(target_tokens | hist_tokens)
                sim = (inter / union) if union else 0.0
            elif partner_id and line.partner_id.id == partner_id and not target_tokens:
                sim = 0.5

            if sim <= 0.0:
                continue

            weight = 2.0 if (partner_id and line.partner_id.id == partner_id) else 1.0
            aid = line.account_id.id
            account_objs[aid] = line.account_id
            scores[aid] = scores.get(aid, 0.0) + (sim * weight)

        if not scores:
            return False
        best_aid, best_score = max(scores.items(), key=lambda kv: kv[1])
        if best_score < 0.4:
            return False
        return account_objs[best_aid]

    @api.onchange("name", "partner_id")
    def _onchange_predict_account(self):
        for line in self:
            if (
                line.move_id
                and line.move_id.state == "draft"
                and line.move_id.move_type in ("in_invoice", "in_refund")
                and line.display_type == "product"
                and not line.product_id
                and (line.name or "").strip()
            ):
                predicted = line._predict_account_from_history()
                if predicted:
                    line.account_id = predicted


class AccountMove(models.Model):
    _inherit = "account.move"

    def action_predict_accounts(self):
        """Run historical account prediction on draft invoice/bill lines without products."""
        updated = 0
        for move in self:
            if move.state != "draft" or not move.is_invoice(include_receipts=True):
                continue
            for line in move.invoice_line_ids:
                if line.display_type != "product" or line.product_id or not (line.name or "").strip():
                    continue
                predicted = line._predict_account_from_history()
                if predicted and predicted != line.account_id:
                    line.account_id = predicted
                    updated += 1
        return updated
