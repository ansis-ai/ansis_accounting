# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class AccountReportSendWizard(models.TransientModel):
    _name = "account.report.send.wizard"
    _description = "Send or Schedule Accounting Report"

    report_id = fields.Many2one("account.report", string="Report", required=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    recipient_ids = fields.Many2many(
        "res.partner",
        string="Recipients",
        required=True,
    )
    export_format = fields.Selection(
        [
            ("pdf", "PDF"),
            ("xlsx", "XLSX"),
            ("both", "PDF & XLSX"),
        ],
        string="Format",
        default="pdf",
        required=True,
    )
    date_preset = fields.Selection(
        [
            ("this_month", "This Month"),
            ("last_month", "Last Month"),
            ("this_quarter", "This Quarter"),
            ("last_quarter", "Last Quarter"),
            ("this_year", "This Financial Year"),
        ],
        string="Period",
        default="this_month",
        required=True,
    )
    create_schedule = fields.Boolean(string="Save as Recurring Schedule", default=False)
    schedule_name = fields.Char(string="Schedule Name")
    interval_type = fields.Selection(
        [
            ("daily", "Daily"),
            ("weekly", "Weekly"),
            ("monthly", "Monthly"),
        ],
        string="Frequency",
        default="monthly",
    )

    def action_send(self):
        self.ensure_one()
        if not self.recipient_ids.filtered("email"):
            raise UserError(_("Selected recipients must have an email address."))

        Schedule = self.env["ansis.account.report.schedule"]
        sched = Schedule.create(
            {
                "name": self.schedule_name or f"{self.report_id.name} ({self.date_preset})",
                "report_id": self.report_id.id,
                "company_id": self.company_id.id,
                "recipient_ids": [(6, 0, self.recipient_ids.ids)],
                "export_format": self.export_format,
                "date_preset": self.date_preset,
                "interval_type": self.interval_type or "monthly",
                "active": bool(self.create_schedule),
            }
        )
        sched.action_send_now()
        if not self.create_schedule:
            sched.unlink()

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Report Sent"),
                "message": _("%s has been queued for email delivery.", self.report_id.name),
                "type": "success",
            },
        }
