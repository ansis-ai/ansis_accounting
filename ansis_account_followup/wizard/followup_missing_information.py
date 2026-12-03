# -*- coding: utf-8 -*-
from odoo import _, fields, models


class AccountFollowupMissingInformationWizard(models.TransientModel):
    _name = "account_followup.missing.information.wizard"
    _description = "Missing Follow-up Information Check"

    partner_ids = fields.Many2many(
        "res.partner",
        string="Customers Missing Email",
        readonly=True,
    )
    ready_partner_ids = fields.Many2many(
        "res.partner",
        "ansis_followup_missing_ready_rel",
        "wizard_id",
        "partner_id",
        string="Ready Customers",
    )

    def action_skip_and_send(self):
        self.ensure_one()
        sent = self.ready_partner_ids.execute_followup()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Follow-up Reminders"),
                "message": _(
                    "Sent reminders to %d customer(s); skipped %d missing email.",
                    sent,
                    len(self.partner_ids),
                ),
                "type": "success",
            },
        }
