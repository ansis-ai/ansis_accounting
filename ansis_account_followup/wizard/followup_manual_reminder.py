# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class AccountFollowupManualReminder(models.TransientModel):
    _name = "account_followup.manual_reminder"
    _description = "Manual Payment Follow-up Reminder Wizard"

    partner_id = fields.Many2one("res.partner", string="Customer", required=True)
    followup_line_id = fields.Many2one(
        "account_followup.followup.line",
        string="Follow-up Level",
        default=lambda self: self.env.context.get("default_followup_line_id"),
    )
    email = fields.Boolean(string="Send Email", default=True)
    print_letter = fields.Boolean(string="Print Follow-up Letter PDF", default=False)
    create_activity = fields.Boolean(string="Schedule Activity", default=False)
    email_recipient_ids = fields.Many2many(
        "res.partner",
        string="Email Recipients",
    )
    subject = fields.Char(
        string="Subject",
        required=True,
        default="Payment Reminder",
    )
    body = fields.Html(string="Message Body", sanitize=False)
    missing_email = fields.Boolean(compute="_compute_missing_email")

    @api.depends("email_recipient_ids.email", "partner_id.email")
    def _compute_missing_email(self):
        for wiz in self:
            recipients = wiz.email_recipient_ids or wiz.partner_id
            wiz.missing_email = not any(p.email for p in recipients)

    @api.onchange("partner_id", "followup_line_id")
    def _onchange_partner_or_level(self):
        for wiz in self:
            if not wiz.partner_id:
                continue
            wiz.partner_id._compute_followup_amounts()
            level = wiz.followup_line_id or wiz.partner_id.followup_line_id
            wiz.followup_line_id = level
            if not wiz.email_recipient_ids:
                wiz.email_recipient_ids = [Command.set([wiz.partner_id.id])]
            if level:
                wiz.email = level.send_email
                wiz.create_activity = level.create_activity
            wiz.subject = _(
                "Payment Reminder: %(level)s - %(partner)s",
                level=level.name if level else _("Overdue Account"),
                partner=wiz.partner_id.name,
            )
            wiz.body = _(
                "<p>Dear %(name)s,</p>"
                "<p>Please review your overdue balance of <strong>%(overdue).2f %(curr)s</strong> "
                "(Total Due: %(due).2f %(curr)s).</p>",
                name=wiz.partner_id.name,
                overdue=wiz.partner_id.total_overdue,
                due=wiz.partner_id.total_due,
                curr=wiz.partner_id.currency_id.name,
            )

    def process_followup(self):
        self.ensure_one()
        today = fields.Date.context_today(self)
        partner = self.partner_id
        recipients = self.email_recipient_ids or partner

        if self.email:
            emails = [p.email for p in recipients if p.email]
            if not emails:
                raise UserError(_("Selected customer/recipients do not have an email address."))
            self.env["mail.mail"].create(
                {
                    "subject": self.subject,
                    "body_html": self.body or "",
                    "email_to": ", ".join(emails),
                    "model": "res.partner",
                    "res_id": partner.id,
                }
            )

        partner.message_post(body=self.body or self.subject, subject=self.subject)

        if self.create_activity:
            partner.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=self.subject,
                note=self.body or "",
                user_id=(partner.followup_responsible_id or self.env.user).id,
                date_deadline=today,
            )

        partner.followup_next_action_date = today + timedelta(days=7)

        if self.print_letter:
            return partner.action_print_followup_letter()

        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Follow-up Processed"),
                "message": _("Follow-up sent for %s.", partner.name),
                "type": "success",
            },
        }
