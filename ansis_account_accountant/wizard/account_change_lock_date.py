# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


LOCK_DATE_FIELDS = (
    "fiscalyear_lock_date",
    "tax_lock_date",
    "sale_lock_date",
    "purchase_lock_date",
    "hard_lock_date",
)

EXCEPTION_DURATION_HOURS = {
    "1h": 1,
    "4h": 4,
    "24h": 24,
    "7d": 24 * 7,
}


class AccountChangeLockDate(models.TransientModel):
    _name = "account.change.lock.date"
    _description = "Change Lock Date"

    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        readonly=True,
        default=lambda self: self.env.company,
    )
    fiscalyear_lock_date = fields.Date(
        string="Global Lock Date",
        default=lambda self: self.env.company.fiscalyear_lock_date,
        help="No users, including Advisers, can edit accounts prior to and inclusive of this date.",
    )
    tax_lock_date = fields.Date(
        string="Tax Return Lock Date",
        default=lambda self: self.env.company.tax_lock_date,
        help="No users can edit tax entries prior to and inclusive of this date.",
    )
    sale_lock_date = fields.Date(
        string="Sales Lock Date",
        default=lambda self: self.env.company.sale_lock_date,
        help="No users can edit sales entries prior to and inclusive of this date.",
    )
    purchase_lock_date = fields.Date(
        string="Purchase Lock Date",
        default=lambda self: self.env.company.purchase_lock_date,
        help="No users can edit purchase entries prior to and inclusive of this date.",
    )
    hard_lock_date = fields.Date(
        string="Hard Lock Date",
        default=lambda self: self.env.company.hard_lock_date,
        help="Irreversible lock date: cannot be removed or moved earlier once set.",
    )

    # Optional temporary exception fields
    create_exception = fields.Boolean(
        string="Create Temporary Exception",
        default=False,
    )
    exception_user_id = fields.Many2one(
        "res.users",
        string="Exception User",
        help="Leave empty to grant the exception to all users.",
    )
    exception_reason = fields.Char(string="Reason")
    exception_duration = fields.Selection(
        selection=[
            ("1h", "1 Hour"),
            ("4h", "4 Hours"),
            ("24h", "24 Hours"),
            ("7d", "7 Days"),
            ("forever", "Forever"),
        ],
        string="Duration",
        default="4h",
    )
    exception_lock_date_field = fields.Selection(
        selection=[
            ("fiscalyear_lock_date", "Global Lock Date"),
            ("tax_lock_date", "Tax Return Lock Date"),
            ("sale_lock_date", "Sales Lock Date"),
            ("purchase_lock_date", "Purchase Lock Date"),
        ],
        string="Exception Lock Field",
        default="fiscalyear_lock_date",
    )
    exception_lock_date = fields.Date(
        string="Exception Lock Date",
        help="Relaxed lock date effective for the duration of the exception.",
    )

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        company = self.env["res.company"].browse(
            res.get("company_id") or self.env.company.id
        )
        for field_name in LOCK_DATE_FIELDS:
            if field_name in fields_list and field_name not in res:
                res[field_name] = company[field_name]
        return res

    def _prepare_exception_vals(self):
        self.ensure_one()
        end_datetime = False
        hours = EXCEPTION_DURATION_HOURS.get(self.exception_duration)
        if hours:
            end_datetime = fields.Datetime.now() + timedelta(hours=hours)
        return {
            "company_id": self.company_id.id,
            "user_id": self.exception_user_id.id or False,
            "reason": self.exception_reason,
            "end_datetime": end_datetime,
            "lock_date_field": self.exception_lock_date_field,
            "lock_date": self.exception_lock_date,
        }

    def change_lock_date(self):
        self.ensure_one()
        if not self.env.user.has_group("account.group_account_manager"):
            raise UserError(
                _("Only Billing/Accounting Administrators can modify lock dates.")
            )

        if self.create_exception:
            if not self.exception_lock_date_field:
                raise UserError(_("Please select a lock date field for the exception."))
            self.env["account.lock_exception"].create(self._prepare_exception_vals())

        company_vals = {}
        for field_name in LOCK_DATE_FIELDS:
            new_val = self[field_name] or False
            old_val = self.company_id[field_name] or False
            if new_val != old_val:
                company_vals[field_name] = new_val

        if company_vals:
            self.company_id.write(company_vals)

        return {"type": "ir.actions.act_window_close"}
