# -*- coding: utf-8 -*-
from odoo import fields, models


class AnsisAccountReportAnnotation(models.Model):
    _name = "ansis.account.report.annotation"
    _description = "Accounting Report Audit Annotation"
    _order = "date desc, id desc"

    report_id = fields.Many2one(
        "account.report",
        string="Report",
        required=True,
        ondelete="cascade",
        index=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    line_key = fields.Char(string="Line Key", required=True, index=True)
    date = fields.Date(string="Period Date", required=True)
    text = fields.Text(string="Annotation", required=True)
    user_id = fields.Many2one(
        "res.users",
        string="Author",
        default=lambda self: self.env.user,
        readonly=True,
    )
