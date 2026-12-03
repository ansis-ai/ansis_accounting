# -*- coding: utf-8 -*-
import base64
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AnsisAccountReportSchedule(models.Model):
    _name = "ansis.account.report.schedule"
    _description = "Scheduled Accounting Report Delivery"
    _order = "next_run_date asc, id desc"

    name = fields.Char(string="Schedule Name", required=True)
    report_id = fields.Many2one("account.report", string="Report", required=True, ondelete="cascade")
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
    )
    recipient_ids = fields.Many2many(
        "res.partner",
        "ansis_report_schedule_partner_rel",
        "schedule_id",
        "partner_id",
        string="Recipients",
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
        string="Date Period",
        default="last_month",
        required=True,
    )
    interval_type = fields.Selection(
        [
            ("daily", "Daily"),
            ("weekly", "Weekly"),
            ("monthly", "Monthly"),
        ],
        string="Frequency",
        default="monthly",
        required=True,
    )
    next_run_date = fields.Date(
        string="Next Send Date",
        required=True,
        default=fields.Date.context_today,
    )
    last_run_at = fields.Datetime(string="Last Sent At", readonly=True)
    active = fields.Boolean(default=True)

    def _next_date_after(self, base_date):
        if self.interval_type == "daily":
            return base_date + timedelta(days=1)
        if self.interval_type == "weekly":
            return base_date + timedelta(weeks=1)
        return base_date + relativedelta(months=1)

    def _build_export_attachments(self, options):
        self.ensure_one()
        Attachment = self.env["ir.attachment"]
        created = Attachment
        report = self.report_id
        safe_name = (report.name or "report").replace(" ", "_")

        if self.export_format in ("pdf", "both"):
            pdf_bytes = report.export_to_pdf(options)
            att = Attachment.create(
                {
                    "name": f"{safe_name}.pdf",
                    "type": "binary",
                    "datas": base64.b64encode(pdf_bytes),
                    "mimetype": "application/pdf",
                    "res_model": self._name,
                    "res_id": self.id,
                }
            )
            created |= att

        if self.export_format in ("xlsx", "both"):
            xlsx_bytes = report.export_to_xlsx(options)
            att = Attachment.create(
                {
                    "name": f"{safe_name}.xlsx",
                    "type": "binary",
                    "datas": base64.b64encode(xlsx_bytes),
                    "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    "res_model": self._name,
                    "res_id": self.id,
                }
            )
            created |= att
        return created

    def action_send_now(self):
        Mail = self.env["mail.mail"]
        sent_mails = Mail
        now = fields.Datetime.now()
        today = fields.Date.context_today(self)

        for sched in self:
            emails = [p.email for p in sched.recipient_ids if p.email]
            if not emails:
                raise UserError(_("Please configure at least one recipient with an email address."))
            report = sched.report_id.with_company(sched.company_id)
            options = report.get_options(
                {
                    "company_ids": [sched.company_id.id],
                    "date": {"filter": sched.date_preset},
                    "apply_preset": True,
                }
            )
            attachments = sched._build_export_attachments(options)
            mail = Mail.create(
                {
                    "subject": _("%(report)s - %(period)s", report=report.name, period=options["date"]["string"]),
                    "email_to": ", ".join(emails),
                    "body_html": _(
                        "<p>Please find attached the scheduled <strong>%(report)s</strong> report "
                        "for period <strong>%(period)s</strong>.</p>",
                        report=report.name,
                        period=options["date"]["string"],
                    ),
                    "attachment_ids": [(6, 0, attachments.ids)],
                }
            )
            sent_mails |= mail
            sched.write(
                {
                    "last_run_at": now,
                    "next_run_date": sched._next_date_after(today),
                }
            )
        return sent_mails

    @api.model
    def _cron_send_scheduled_reports(self):
        today = fields.Date.context_today(self)
        due = self.search([("active", "=", True), ("next_run_date", "<=", today)])
        if due:
            due.action_send_now()
        return len(due)
