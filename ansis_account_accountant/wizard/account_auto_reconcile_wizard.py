# -*- coding: utf-8 -*-
from collections import defaultdict

from odoo import _, fields, models


class AccountAutoReconcileWizard(models.TransientModel):
    _name = "account.auto.reconcile.wizard"
    _description = "Auto Reconcile Wizard"

    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )
    from_date = fields.Date(string="From Date")
    to_date = fields.Date(string="To Date")
    account_ids = fields.Many2many(
        "account.account",
        string="Accounts",
        domain="[('company_ids', 'parent_of', company_id), ('reconcile', '=', True)]",
    )
    partner_ids = fields.Many2many(
        "res.partner",
        string="Partners",
    )
    line_ids = fields.Many2many(
        "account.move.line",
        string="Journal Items",
    )
    search_mode = fields.Selection(
        selection=[
            ("one_to_one", "One-to-one exact match"),
            ("zero_balance", "Full balance matches zero"),
        ],
        string="Search Mode",
        required=True,
        default="one_to_one",
    )

    def _get_candidate_lines(self):
        self.ensure_one()
        if self.line_ids:
            domain = [
                ("id", "in", self.line_ids.ids),
                ("company_id", "=", self.company_id.id),
                ("parent_state", "=", "posted"),
                ("account_id.reconcile", "=", True),
                ("reconciled", "=", False),
            ]
        else:
            domain = [
                ("company_id", "=", self.company_id.id),
                ("parent_state", "=", "posted"),
                ("account_id.reconcile", "=", True),
                ("reconciled", "=", False),
            ]
            if self.account_ids:
                domain.append(("account_id", "in", self.account_ids.ids))
            else:
                domain.append(
                    (
                        "account_id.account_type",
                        "in",
                        ("asset_receivable", "liability_payable"),
                    )
                )
            if self.partner_ids:
                domain.append(("partner_id", "in", self.partner_ids.ids))
        if self.from_date:
            domain.append(("date", ">=", self.from_date))
        if self.to_date:
            domain.append(("date", "<=", self.to_date))

        return self.env["account.move.line"].search(
            domain, order="date asc, id asc"
        )

    def _reconcile_one_to_one(self, lines):
        """Pair debit & credit lines FIFO on exact residual match."""
        matched_ids = []
        company_currency = self.company_id.currency_id
        debits = [l for l in lines if l.amount_residual > 0]
        credits_by_key = defaultdict(list)

        for credit_line in lines:
            if credit_line.amount_residual >= 0:
                continue
            curr = credit_line.currency_id or company_currency
            if curr != company_currency:
                key = ("curr", round(-credit_line.amount_residual_currency, curr.decimal_places))
            else:
                key = ("comp", round(-credit_line.amount_residual, company_currency.decimal_places))
            credits_by_key[key].append(credit_line)

        for debit_line in debits:
            curr = debit_line.currency_id or company_currency
            if curr != company_currency:
                key = ("curr", round(debit_line.amount_residual_currency, curr.decimal_places))
            else:
                key = ("comp", round(debit_line.amount_residual, company_currency.decimal_places))
            candidates = credits_by_key.get(key)
            if candidates:
                credit_line = candidates.pop(0)
                if not debit_line.reconciled and not credit_line.reconciled:
                    (debit_line + credit_line).reconcile()
                    matched_ids.extend([debit_line.id, credit_line.id])
        return matched_ids

    def auto_reconcile(self):
        self.ensure_one()
        candidates = self._get_candidate_lines()
        grouped = defaultdict(lambda: self.env["account.move.line"])
        for line in candidates:
            key = (line.account_id.id, line.partner_id.id, line.currency_id.id)
            grouped[key] |= line

        reconciled_ids = []
        company_currency = self.company_id.currency_id

        for (_acc_id, _partner_id, curr_id), group_lines in grouped.items():
            if len(group_lines) < 2:
                continue
            curr = self.env["res.currency"].browse(curr_id) or company_currency
            if self.search_mode == "zero_balance":
                has_debit = any(l.amount_residual > 0 for l in group_lines)
                has_credit = any(l.amount_residual < 0 for l in group_lines)
                total_comp = sum(group_lines.mapped("amount_residual"))
                total_curr = sum(group_lines.mapped("amount_residual_currency"))
                is_zero = (
                    curr.is_zero(total_curr)
                    if curr != company_currency
                    else company_currency.is_zero(total_comp)
                )
                if has_debit and has_credit and is_zero:
                    group_lines.reconcile()
                    reconciled_ids.extend(group_lines.ids)
                    continue

            reconciled_ids.extend(self._reconcile_one_to_one(group_lines))

        if not reconciled_ids:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Auto-Reconcile"),
                    "message": _("No matching journal items were found to reconcile."),
                    "type": "warning",
                    "sticky": False,
                },
            }

        return {
            "name": _("Reconciled Journal Items"),
            "type": "ir.actions.act_window",
            "res_model": "account.move.line",
            "view_mode": "list,form",
            "domain": [("id", "in", reconciled_ids)],
        }
