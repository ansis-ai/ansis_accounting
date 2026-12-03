# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountMulticurrencyRevaluationWizard(models.TransientModel):
    _name = "account.multicurrency.revaluation.wizard"
    _description = "Multicurrency Revaluation Adjustment Wizard"

    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        readonly=True,
    )
    date = fields.Date(
        string="Revaluation Date",
        required=True,
        default=fields.Date.context_today,
    )
    reversal_date = fields.Date(
        string="Reversal Date",
        required=True,
        default=lambda self: fields.Date.context_today(self) + timedelta(days=1),
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        required=True,
        domain="[('type', '=', 'general'), ('company_id', '=', company_id)]",
    )
    expense_provision_account_id = fields.Many2one(
        "account.account",
        string="Expense Account (Unrealized Loss)",
        required=True,
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost'))]",
    )
    income_provision_account_id = fields.Many2one(
        "account.account",
        string="Income Account (Unrealized Gain)",
        required=True,
        domain="[('account_type', 'in', ('income', 'income_other'))]",
    )
    line_ids = fields.One2many(
        "account.multicurrency.revaluation.wizard.line",
        "wizard_id",
        string="Revaluation Lines",
    )
    total_adjustment = fields.Monetary(
        string="Total Adjustment",
        currency_field="currency_id",
        compute="_compute_total_adjustment",
    )

    @api.depends("line_ids.adjustment")
    def _compute_total_adjustment(self):
        for rec in self:
            rec.total_adjustment = sum(rec.line_ids.mapped("adjustment"))

    def create_entries(self):
        self.ensure_one()
        if self.reversal_date <= self.date:
            raise UserError(_("Reversal Date must be after Revaluation Date."))

        comp_curr = self.company_id.currency_id
        adj_lines = self.line_ids.filtered(lambda l: not comp_curr.is_zero(l.adjustment))
        if not adj_lines:
            raise UserError(_("There are no non-zero currency adjustments to post."))

        move_lines = []
        reverse_lines = []
        for line in adj_lines:
            adj = comp_curr.round(line.adjustment)
            label = _("FX Revaluation (%s): %s", line.currency_id.name, line.account_id.display_name)
            if adj > 0:
                move_lines.append(
                    (
                        0,
                        0,
                        {
                            "name": label,
                            "account_id": line.account_id.id,
                            "currency_id": line.currency_id.id,
                            "amount_currency": 0.0,
                            "debit": adj,
                            "credit": 0.0,
                        },
                    )
                )
                move_lines.append(
                    (
                        0,
                        0,
                        {
                            "name": label,
                            "account_id": self.income_provision_account_id.id,
                            "currency_id": line.currency_id.id,
                            "amount_currency": 0.0,
                            "debit": 0.0,
                            "credit": adj,
                        },
                    )
                )
                reverse_lines.append(
                    (
                        0,
                        0,
                        {
                            "name": _("Reversal: %s", label),
                            "account_id": line.account_id.id,
                            "currency_id": line.currency_id.id,
                            "amount_currency": 0.0,
                            "debit": 0.0,
                            "credit": adj,
                        },
                    )
                )
                reverse_lines.append(
                    (
                        0,
                        0,
                        {
                            "name": _("Reversal: %s", label),
                            "account_id": self.income_provision_account_id.id,
                            "currency_id": line.currency_id.id,
                            "amount_currency": 0.0,
                            "debit": adj,
                            "credit": 0.0,
                        },
                    )
                )
            else:
                loss = abs(adj)
                move_lines.append(
                    (
                        0,
                        0,
                        {
                            "name": label,
                            "account_id": self.expense_provision_account_id.id,
                            "currency_id": line.currency_id.id,
                            "amount_currency": 0.0,
                            "debit": loss,
                            "credit": 0.0,
                        },
                    )
                )
                move_lines.append(
                    (
                        0,
                        0,
                        {
                            "name": label,
                            "account_id": line.account_id.id,
                            "currency_id": line.currency_id.id,
                            "amount_currency": 0.0,
                            "debit": 0.0,
                            "credit": loss,
                        },
                    )
                )
                reverse_lines.append(
                    (
                        0,
                        0,
                        {
                            "name": _("Reversal: %s", label),
                            "account_id": self.expense_provision_account_id.id,
                            "currency_id": line.currency_id.id,
                            "amount_currency": 0.0,
                            "debit": 0.0,
                            "credit": loss,
                        },
                    )
                )
                reverse_lines.append(
                    (
                        0,
                        0,
                        {
                            "name": _("Reversal: %s", label),
                            "account_id": line.account_id.id,
                            "currency_id": line.currency_id.id,
                            "amount_currency": 0.0,
                            "debit": loss,
                            "credit": 0.0,
                        },
                    )
                )

        Move = self.env["account.move"].with_company(self.company_id)
        adj_move = Move.create(
            {
                "move_type": "entry",
                "date": self.date,
                "journal_id": self.journal_id.id,
                "ref": _("Unrealized Currency Revaluation as of %s", self.date),
                "line_ids": move_lines,
            }
        )
        adj_move.action_post()

        rev_move = Move.create(
            {
                "move_type": "entry",
                "date": self.reversal_date,
                "journal_id": self.journal_id.id,
                "ref": _("Reversal of %s", adj_move.name),
                "line_ids": reverse_lines,
            }
        )
        rev_move.action_post()

        # Persist chosen defaults back on company for next run
        self.company_id.write(
            {
                "account_revaluation_journal_id": self.journal_id.id,
                "account_revaluation_expense_account_id": self.expense_provision_account_id.id,
                "account_revaluation_income_account_id": self.income_provision_account_id.id,
            }
        )

        created_ids = (adj_move | rev_move).ids
        return {
            "type": "ir.actions.act_window",
            "name": _("Currency Revaluation Entries"),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("id", "in", created_ids)],
        }


class AccountMulticurrencyRevaluationWizardLine(models.TransientModel):
    _name = "account.multicurrency.revaluation.wizard.line"
    _description = "Multicurrency Revaluation Wizard Line"

    wizard_id = fields.Many2one(
        "account.multicurrency.revaluation.wizard",
        required=True,
        ondelete="cascade",
    )
    account_id = fields.Many2one("account.account", required=True)
    currency_id = fields.Many2one("res.currency", required=True)
    company_currency_id = fields.Many2one(
        "res.currency",
        string="Company Currency",
        related="wizard_id.currency_id",
        readonly=True,
    )
    balance_currency = fields.Monetary(string="Balance in Currency", currency_field="currency_id")
    balance_operation = fields.Monetary(string="Historical Balance", currency_field="company_currency_id")
    balance_current = fields.Monetary(string="Closing Balance", currency_field="company_currency_id")
    adjustment = fields.Monetary(string="Adjustment", currency_field="company_currency_id")
