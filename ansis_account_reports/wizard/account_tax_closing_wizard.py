# -*- coding: utf-8 -*-
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class AccountTaxClosingWizard(models.TransientModel):
    _name = "account.tax.closing.wizard"
    _description = "Tax Closing Entry Wizard"

    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )
    company_currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        readonly=True,
    )
    date_from = fields.Date(string="From Date", required=True)
    date_to = fields.Date(string="To Date", required=True)
    journal_id = fields.Many2one(
        "account.journal",
        string="Tax Journal",
        required=True,
        precompute=True,
        domain="[('company_id', '=', company_id), ('type', '=', 'general')]",
        compute="_compute_defaults",
        store=True,
        readonly=False,
    )
    tax_payable_account_id = fields.Many2one(
        "account.account",
        string="Tax Payable Account",
        required=True,
        precompute=True,
        domain="[('company_ids', 'parent_of', company_id), ('deprecated', '=', False)]",
        compute="_compute_defaults",
        store=True,
        readonly=False,
    )
    tax_receivable_account_id = fields.Many2one(
        "account.account",
        string="Tax Receivable Account",
        required=True,
        precompute=True,
        domain="[('company_ids', 'parent_of', company_id), ('deprecated', '=', False)]",
        compute="_compute_defaults",
        store=True,
        readonly=False,
    )
    update_tax_lock_date = fields.Boolean(
        string="Set Tax Return Lock Date to Period End",
        default=True,
    )
    report_id = fields.Many2one("account.report", string="Tax Report")
    schedule_next_reminder = fields.Boolean(
        string="Schedule Next Tax Deadline Reminder",
        default=True,
    )
    net_tax_amount = fields.Monetary(
        string="Net Tax Payable (+)/Receivable (-)",
        currency_field="company_currency_id",
        compute="_compute_net_tax",
    )

    @api.depends("company_id")
    def _compute_defaults(self):
        Journal = self.env["account.journal"]
        Account = self.env["account.account"]
        for wiz in self:
            comp = wiz.company_id or self.env.company
            if not wiz.journal_id:
                wiz.journal_id = Journal.search(
                    [("company_id", "=", comp.id), ("type", "=", "general")],
                    limit=1,
                )
            if not wiz.tax_payable_account_id:
                wiz.tax_payable_account_id = Account.search(
                    [
                        ("company_ids", "parent_of", comp.id),
                        ("account_type", "=", "liability_current"),
                    ],
                    limit=1,
                )
            if not wiz.tax_receivable_account_id:
                wiz.tax_receivable_account_id = Account.search(
                    [
                        ("company_ids", "parent_of", comp.id),
                        ("account_type", "=", "asset_current"),
                    ],
                    limit=1,
                )

    def _get_tax_account_balances(self):
        self.ensure_one()
        dom = [
            ("company_id", "=", self.company_id.id),
            ("parent_state", "=", "posted"),
            ("date", ">=", self.date_from),
            ("date", "<=", self.date_to),
            ("tax_line_id", "!=", False),
        ]
        if self.company_id.tax_lock_date:
            dom.append(("date", ">", self.company_id.tax_lock_date))

        rows = self.env["account.move.line"]._read_group(
            domain=dom,
            groupby=["account_id"],
            aggregates=["balance:sum"],
        )
        return [(acc, float(bal or 0.0)) for acc, bal in rows if acc and not self.company_currency_id.is_zero(bal)]

    @api.depends("company_id", "date_from", "date_to")
    def _compute_net_tax(self):
        for wiz in self:
            if not wiz.date_from or not wiz.date_to:
                wiz.net_tax_amount = 0.0
                continue
            balances = wiz._get_tax_account_balances()
            # Credit balance (<0) on tax account is tax payable (+)
            wiz.net_tax_amount = -sum(bal for _acc, bal in balances)

    def action_create_closing_entry(self):
        self.ensure_one()
        if self.date_from > self.date_to:
            raise UserError(_("From Date must be on or before To Date."))

        balances = self._get_tax_account_balances()
        if not balances:
            raise UserError(_("No unclosed tax balances found for the selected period."))

        comp_curr = self.company_currency_id
        line_cmds = []
        total_clearing = 0.0
        for acc, bal in balances:
            # Negate existing tax account balance to clear it to zero
            clear_bal = comp_curr.round(-bal)
            total_clearing += clear_bal
            line_cmds.append(
                Command.create(
                    {
                        "name": _("Tax Closing (%s - %s)", self.date_from, self.date_to),
                        "account_id": acc.id,
                        "debit": clear_bal if clear_bal > 0 else 0.0,
                        "credit": -clear_bal if clear_bal < 0 else 0.0,
                    }
                )
            )

        net_bal = comp_curr.round(-total_clearing)
        if not comp_curr.is_zero(net_bal):
            target_acc = (
                self.tax_payable_account_id
                if net_bal < 0
                else self.tax_receivable_account_id
            )
            line_cmds.append(
                Command.create(
                    {
                        "name": _("Net Tax Payable / Receivable"),
                        "account_id": target_acc.id,
                        "debit": net_bal if net_bal > 0 else 0.0,
                        "credit": -net_bal if net_bal < 0 else 0.0,
                    }
                )
            )

        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": self.date_to,
                "journal_id": self.journal_id.id,
                "company_id": self.company_id.id,
                "ref": _("Tax Closing %s - %s", self.date_from, self.date_to),
                "line_ids": line_cmds,
            }
        )
        move.action_post()

        if self.update_tax_lock_date and (
            not self.company_id.tax_lock_date or self.date_to > self.company_id.tax_lock_date
        ):
            self.company_id.write({"tax_lock_date": self.date_to})

        if self.report_id:
            self.report_id.apply_tax_carryover(
                {
                    "company_ids": [self.company_id.id],
                    "date": {
                        "filter": "custom",
                        "date_from": self.date_from.isoformat(),
                        "date_to": self.date_to.isoformat(),
                    },
                }
            )
        if self.schedule_next_reminder:
            self.company_id.action_schedule_next_tax_reminder(period_end=self.date_to)

        return {
            "name": _("Tax Closing Entry"),
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "view_mode": "form",
            "res_id": move.id,
        }
