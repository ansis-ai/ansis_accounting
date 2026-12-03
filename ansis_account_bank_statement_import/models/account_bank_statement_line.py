# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    unique_import_id = fields.Char(
        string="Import ID",
        readonly=True,
        copy=False,
        index="btree_not_null",
        help="Unique identifier used to prevent importing the same bank transaction twice.",
    )

    _sql_constraints = [
        (
            "unique_import_id",
            "unique (unique_import_id)",
            "A bank account transaction can be imported only once!",
        ),
    ]
