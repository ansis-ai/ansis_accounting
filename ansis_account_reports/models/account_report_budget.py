# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountReportBudget(models.Model):
    _name = "account.report.budget"
    _description = "Financial Report Budget"
    _order = "sequence asc, id desc"

    name = fields.Char(string="Budget Name", required=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )
    active = fields.Boolean(default=True)
    item_ids = fields.One2many(
        "account.report.budget.item",
        "budget_id",
        string="Budget Lines",
    )


class AccountReportBudgetItem(models.Model):
    _name = "account.report.budget.item"
    _description = "Financial Report Budget Line"
    _order = "date asc, account_id asc, id asc"

    budget_id = fields.Many2one(
        "account.report.budget",
        string="Budget",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        "res.company",
        related="budget_id.company_id",
        store=True,
        readonly=True,
    )
    company_currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        readonly=True,
    )
    account_id = fields.Many2one(
        "account.account",
        string="Account",
        required=True,
        domain="[('deprecated', '=', False)]",
    )
    date = fields.Date(string="Date", required=True)
    amount = fields.Monetary(
        string="Budgeted Amount",
        currency_field="company_currency_id",
        required=True,
        default=0.0,
    )
