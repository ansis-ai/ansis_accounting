# -*- coding: utf-8 -*-
import calendar
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models


PERIODICITY_MONTHS = {
    "monthly": 1,
    "trimester": 3,
    "semester": 6,
    "year": 12,
}


class ResCompany(models.Model):
    _inherit = "res.company"

    account_tax_periodicity = fields.Selection(
        [
            ("monthly", "Monthly"),
            ("trimester", "Quarterly"),
            ("semester", "Semi-Annually"),
            ("year", "Annually"),
        ],
        string="Tax Return Periodicity",
        default="trimester",
        required=True,
    )
    account_tax_periodicity_reminder_day = fields.Integer(
        string="Reminder Offset (Days After Period End)",
        default=7,
        help="Number of days after the end of a tax period for the return filing deadline.",
    )
    account_tax_next_activity_date = fields.Date(
        string="Next Tax Return Reminder",
    )

    def _compute_next_tax_due_date(self, period_end=None):
        self.ensure_one()
        base = period_end or fields.Date.context_today(self)
        months = PERIODICITY_MONTHS.get(self.account_tax_periodicity, 3)
        target_month = base + relativedelta(months=months)
        last_day = calendar.monthrange(target_month.year, target_month.month)[1]
        next_period_end = target_month.replace(day=last_day)
        offset = max(0, int(self.account_tax_periodicity_reminder_day or 0))
        return next_period_end + timedelta(days=offset)

    def action_schedule_next_tax_reminder(self, period_end=None):
        """Schedule a mail.activity tax filing reminder on the company partner."""
        activities = self.env["mail.activity"]
        todo_type = self.env.ref("mail.mail_activity_data_todo")
        partner_model = self.env["ir.model"]._get("res.partner")

        for comp in self:
            due_date = comp._compute_next_tax_due_date(period_end=period_end)
            partner = comp.partner_id
            act = activities.create(
                {
                    "res_model_id": partner_model.id,
                    "res_id": partner.id,
                    "activity_type_id": todo_type.id,
                    "summary": _("Tax Return Filing Due (%s)", comp.name),
                    "note": _(
                        "<p>Scheduled tax return reminder for period ending before %s.</p>",
                        due_date,
                    ),
                    "date_deadline": due_date,
                    "user_id": self.env.user.id,
                }
            )
            comp.account_tax_next_activity_date = due_date
            activities |= act
        return activities

    @api.model
    def _cron_send_tax_return_reminders(self):
        today = fields.Date.context_today(self)
        due_companies = self.search(
            [
                ("account_tax_next_activity_date", "!=", False),
                ("account_tax_next_activity_date", "<=", today),
            ]
        )
        if due_companies:
            due_companies.action_schedule_next_tax_reminder(period_end=today)
        return len(due_companies)


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    account_tax_periodicity = fields.Selection(
        related="company_id.account_tax_periodicity",
        readonly=False,
    )
    account_tax_periodicity_reminder_day = fields.Integer(
        related="company_id.account_tax_periodicity_reminder_day",
        readonly=False,
    )
    account_tax_next_activity_date = fields.Date(
        related="company_id.account_tax_next_activity_date",
        readonly=False,
    )
