# -*- coding: utf-8 -*-
from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class AccountReconcileWizard(models.TransientModel):
    _name = "account.reconcile.wizard"
    _description = "Account Reconciliation Wizard"

    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        readonly=True,
        precompute=True,
        default=lambda self: self.env.company,
        compute="_compute_lines_info",
        store=True,
    )
    move_line_ids = fields.Many2many(
        "account.move.line",
        string="Journal Items",
        required=True,
    )
    reco_account_id = fields.Many2one(
        "account.account",
        string="Reconcile Account",
        precompute=True,
        compute="_compute_lines_info",
        store=True,
    )
    company_currency_id = fields.Many2one(
        "res.currency",
        string="Company Currency",
        related="company_id.currency_id",
        readonly=True,
    )
    reco_currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        precompute=True,
        compute="_compute_lines_info",
        store=True,
    )
    amount = fields.Monetary(
        string="Write-off Amount",
        currency_field="company_currency_id",
        compute="_compute_amounts",
    )
    amount_currency = fields.Monetary(
        string="Write-off Amount in Currency",
        currency_field="reco_currency_id",
        compute="_compute_amounts",
    )
    is_write_off_required = fields.Boolean(
        string="Write-off Required",
        compute="_compute_amounts",
    )
    allow_partials = fields.Boolean(
        string="Allow Partials",
        compute="_compute_amounts",
    )
    force_partials = fields.Boolean(string="Force Partial Reconciliation", default=False)
    date = fields.Date(
        string="Date",
        required=True,
        default=fields.Date.context_today,
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        domain="[('company_id', '=', company_id), ('type', '=', 'general')]",
        compute="_compute_journal_id",
        store=True,
        readonly=False,
    )
    account_id = fields.Many2one(
        "account.account",
        string="Write-off Account",
        domain="[('company_ids', 'parent_of', company_id), ('deprecated', '=', False)]",
    )
    tax_id = fields.Many2one(
        "account.tax",
        string="Tax",
        domain="[('company_id', '=', company_id), ('type_tax_use', 'in', ('sale', 'purchase'))]",
    )
    label = fields.Char(string="Label", default="Write-Off")
    to_check = fields.Boolean(string="To Check", default=False)
    reco_model_id = fields.Many2one(
        "account.reconcile.model",
        string="Reconciliation Model",
        domain="[('company_id', '=', company_id), ('rule_type', '=', 'writeoff_button')]",
    )
    is_rec_pay_account = fields.Boolean(
        compute="_compute_is_rec_pay_account",
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        line_ids = res.get("move_line_ids") or self.env.context.get("default_move_line_ids")
        if not line_ids and self.env.context.get("active_model") == "account.move.line":
            line_ids = self.env.context.get("active_ids")
        if line_ids:
            # Handle both raw id list and Command tuples
            if isinstance(line_ids, (list, tuple)) and line_ids and isinstance(line_ids[0], int):
                lines = self.env["account.move.line"].browse(line_ids)
            else:
                lines = self.env["account.move.line"].browse(
                    self.env.context.get("active_ids", [])
                )
            if lines:
                self._validate_lines(lines)
                res["move_line_ids"] = [Command.set(lines.ids)]
                res["company_id"] = lines.company_id.id
        return res

    @api.model
    def _validate_lines(self, lines):
        if not lines:
            raise UserError(_("Please select at least one journal item to reconcile."))
        if len(lines.company_id) > 1:
            raise UserError(
                _("All journal items to reconcile must belong to the same company.")
            )
        if any(line.parent_state != "posted" for line in lines):
            raise UserError(_("Only posted journal items can be reconciled."))
        if any(not line.account_id.reconcile for line in lines):
            raise UserError(
                _(
                    "All selected journal items must be on reconcilable accounts "
                    "(%s).",
                    ", ".join(
                        lines.filtered(lambda l: not l.account_id.reconcile)
                        .mapped("account_id.display_name")
                    ),
                )
            )
        if len(lines.account_id) > 1:
            raise UserError(
                _("All selected journal items must belong to the same account.")
            )
        if any(line.reconciled for line in lines):
            raise UserError(_("One or more selected journal items are already reconciled."))

    @api.depends("move_line_ids")
    def _compute_lines_info(self):
        for wizard in self:
            lines = wizard.move_line_ids
            if not lines:
                wizard.company_id = self.env.company
                wizard.reco_account_id = False
                wizard.reco_currency_id = self.env.company.currency_id
                continue

            wizard.company_id = lines.company_id[:1]
            wizard.reco_account_id = lines.account_id[:1]
            currencies = lines.currency_id
            wizard.reco_currency_id = (
                currencies[0]
                if len(currencies) == 1
                else wizard.company_id.currency_id
            )

    @api.depends("reco_account_id")
    def _compute_is_rec_pay_account(self):
        for wizard in self:
            wizard.is_rec_pay_account = wizard.reco_account_id.account_type in (
                "asset_receivable",
                "liability_payable",
            )

    @api.depends("company_id")
    def _compute_journal_id(self):
        for wizard in self:
            if not wizard.journal_id or wizard.journal_id.company_id != wizard.company_id:
                wizard.journal_id = self.env["account.journal"].search(
                    [
                        ("company_id", "=", wizard.company_id.id),
                        ("type", "=", "general"),
                    ],
                    limit=1,
                )

    @api.depends("move_line_ids", "reco_currency_id", "company_currency_id")
    def _compute_amounts(self):
        for wizard in self:
            lines = wizard.move_line_ids
            if not lines:
                wizard.amount = 0.0
                wizard.amount_currency = 0.0
                wizard.is_write_off_required = False
                wizard.allow_partials = False
                continue

            comp_curr = wizard.company_currency_id
            reco_curr = wizard.reco_currency_id or comp_curr

            total_company = sum(lines.mapped("amount_residual"))
            if len(lines.currency_id) == 1 and reco_curr != comp_curr:
                total_curr = sum(lines.mapped("amount_residual_currency"))
                is_zero = reco_curr.is_zero(total_curr)
            else:
                total_curr = total_company
                is_zero = comp_curr.is_zero(total_company)

            wizard.amount = total_company
            wizard.amount_currency = total_curr
            wizard.is_write_off_required = not is_zero

            # Allow partial reconciliation when there are both debit and credit residuals
            has_debit = any(l.amount_residual > 0 for l in lines)
            has_credit = any(l.amount_residual < 0 for l in lines)
            wizard.allow_partials = bool(wizard.is_write_off_required and has_debit and has_credit)

    @api.onchange("reco_model_id")
    def _onchange_reco_model_id(self):
        if self.reco_model_id and self.reco_model_id.line_ids:
            first_line = self.reco_model_id.line_ids[0]
            self.account_id = first_line.account_id
            self.label = first_line.label or self.reco_model_id.name
            self.tax_id = first_line.tax_ids[:1]
            if first_line.journal_id:
                self.journal_id = first_line.journal_id

    def _create_write_off_move(self):
        self.ensure_one()
        if not self.account_id:
            raise UserError(_("Please select a Write-off Account."))
        if not self.journal_id:
            raise UserError(_("Please select a Journal for the write-off entry."))

        comp_curr = self.company_currency_id
        reco_curr = self.reco_currency_id or comp_curr
        partner = self.move_line_ids.partner_id[:1] if len(self.move_line_ids.partner_id) == 1 else self.env["res.partner"]

        # Counterpart line on reco_account_id must offset the open residual of move_line_ids.
        counterpart_balance = comp_curr.round(-self.amount)
        counterpart_amount_curr = reco_curr.round(-self.amount_currency)

        # Balancing write-off side is the opposite of the counterpart line.
        writeoff_total_balance = -counterpart_balance
        writeoff_total_curr = -counterpart_amount_curr

        move_lines = [
            {
                "name": self.label or _("Write-Off"),
                "account_id": self.reco_account_id.id,
                "partner_id": partner.id or False,
                "currency_id": reco_curr.id,
                "amount_currency": counterpart_amount_curr,
                "balance": counterpart_balance,
            }
        ]

        if self.tax_id:
            sign = 1 if writeoff_total_curr >= 0 else -1
            tax_res = self.tax_id.with_context(force_price_include=True).compute_all(
                abs(writeoff_total_curr),
                currency=reco_curr,
                quantity=1.0,
                partner=partner,
            )
            base_curr = reco_curr.round(sign * tax_res["total_excluded"])
            tax_lines_vals = []
            running_balance = 0.0

            for tax_item in tax_res["taxes"]:
                tax_curr = reco_curr.round(sign * tax_item["amount"])
                if reco_curr != comp_curr:
                    tax_bal = reco_curr._convert(
                        tax_curr, comp_curr, self.company_id, self.date
                    )
                else:
                    tax_bal = tax_curr
                tax_account_id = tax_item.get("account_id") or self.account_id.id
                running_balance += tax_bal
                tax_lines_vals.append(
                    {
                        "name": tax_item.get("name") or self.tax_id.name,
                        "account_id": tax_account_id,
                        "partner_id": partner.id or False,
                        "currency_id": reco_curr.id,
                        "amount_currency": tax_curr,
                        "balance": tax_bal,
                        "tax_repartition_line_id": tax_item.get("tax_repartition_line_id"),
                        "tax_tag_ids": [Command.set(tax_item.get("tag_ids", []))],
                    }
                )

            # Force exact zero balance on the write-off move by absorbing any FX rounding on base line.
            base_balance = comp_curr.round(writeoff_total_balance - running_balance)
            move_lines.append(
                {
                    "name": self.label or _("Write-Off"),
                    "account_id": self.account_id.id,
                    "partner_id": partner.id or False,
                    "currency_id": reco_curr.id,
                    "amount_currency": base_curr,
                    "balance": base_balance,
                    "tax_ids": [Command.set(self.tax_id.ids)],
                }
            )
            move_lines.extend(tax_lines_vals)
        else:
            move_lines.append(
                {
                    "name": self.label or _("Write-Off"),
                    "account_id": self.account_id.id,
                    "partner_id": partner.id or False,
                    "currency_id": reco_curr.id,
                    "amount_currency": writeoff_total_curr,
                    "balance": writeoff_total_balance,
                }
            )

        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": self.date,
                "journal_id": self.journal_id.id,
                "company_id": self.company_id.id,
                "ref": self.label or _("Write-Off"),
                "checked": not self.to_check,
                "line_ids": [Command.create(vals) for vals in move_lines],
            }
        )
        move.action_post()
        return move

    def reconcile(self):
        self.ensure_one()
        self._validate_lines(self.move_line_ids)

        if not self.is_write_off_required or self.force_partials:
            self.move_line_ids.reconcile()
            return {"type": "ir.actions.act_window_close"}

        writeoff_move = self._create_write_off_move()
        counterpart_lines = writeoff_move.line_ids.filtered(
            lambda l: l.account_id == self.reco_account_id
        )
        (self.move_line_ids + counterpart_lines).reconcile()
        return {"type": "ir.actions.act_window_close"}

    def reconcile_open(self):
        self.ensure_one()
        if not self.allow_partials:
            raise UserError(
                _("Partial reconciliation requires both debit and credit items.")
            )
        self.force_partials = True
        return self.reconcile()
