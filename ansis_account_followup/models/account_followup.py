# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountFollowupLine(models.Model):
    _name = "account_followup.followup.line"
    _description = "Follow-up Level"
    _order = "delay asc, id asc"

    name = fields.Char(string="Description", required=True, translate=True)
    delay = fields.Integer(
        string="Due Days",
        required=True,
        default=15,
        help="Number of days after the due date of an invoice to trigger this follow-up level.",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
        ondelete="cascade",
    )
    send_email = fields.Boolean(string="Send Email", default=True)
    send_sms = fields.Boolean(string="Send SMS", default=False)
    create_activity = fields.Boolean(string="Schedule Activity", default=False)
    activity_summary = fields.Char(string="Activity Summary", default="Follow up overdue payment")
    activity_note = fields.Html(string="Activity Note")
    mail_template_id = fields.Many2one(
        "mail.template",
        string="Email Template",
        domain="[('model', '=', 'res.partner')]",
    )
    auto_execute = fields.Boolean(string="Automatic", default=False)

    _sql_constraints = [
        (
            "company_delay_uniq",
            "unique(company_id, delay)",
            "Follow-up delay days must be unique per company.",
        ),
    ]


class ResPartner(models.Model):
    _inherit = "res.partner"

    followup_reminder_type = fields.Selection(
        [
            ("automatic", "Automatic"),
            ("manual", "Manual"),
        ],
        string="Reminder Type",
        default="automatic",
    )
    followup_next_action_date = fields.Date(string="Next Reminder Date", copy=False)
    followup_responsible_id = fields.Many2one(
        "res.users",
        string="Follow-up Responsible",
    )
    total_due = fields.Monetary(
        string="Total Due",
        currency_field="currency_id",
        compute="_compute_followup_amounts",
    )
    total_overdue = fields.Monetary(
        string="Total Overdue",
        currency_field="currency_id",
        compute="_compute_followup_amounts",
    )
    followup_line_id = fields.Many2one(
        "account_followup.followup.line",
        string="Follow-up Level",
        compute="_compute_followup_amounts",
    )
    followup_status = fields.Selection(
        [
            ("in_need_of_action", "In need of action"),
            ("with_overdue_invoices", "With overdue invoices"),
            ("no_action_needed", "No action needed"),
        ],
        string="Follow-up Status",
        compute="_compute_followup_amounts",
    )

    @api.depends("followup_next_action_date")
    def _compute_followup_amounts(self):
        today = fields.Date.context_today(self)
        company = self.env.company
        Aml = self.env["account.move.line"]
        levels = self.env["account_followup.followup.line"].search(
            [("company_id", "=", company.id)],
            order="delay asc",
        )
        if not levels:
            levels = self.env["account_followup.followup.line"].search(
                [("company_id", "=", False)],
                order="delay asc",
            )
        for partner in self:
            open_amls = Aml.search(
                [
                    ("partner_id", "=", partner.id),
                    ("company_id", "=", company.id),
                    ("parent_state", "=", "posted"),
                    ("account_id.account_type", "=", "asset_receivable"),
                    ("reconciled", "=", False),
                ]
            )
            tot_due = sum(open_amls.mapped("amount_residual"))
            overdue_amls = open_amls.filtered(
                lambda l: (l.date_maturity or l.date) and (l.date_maturity or l.date) < today and l.amount_residual > 0
            )
            tot_overdue = sum(overdue_amls.mapped("amount_residual"))

            matched_level = False
            if overdue_amls and levels:
                max_days = max((today - (l.date_maturity or l.date)).days for l in overdue_amls)
                eligible = levels.filtered(lambda lv: lv.delay <= max_days)
                if eligible:
                    matched_level = eligible[-1]

            partner.total_due = company.currency_id.round(tot_due)
            partner.total_overdue = company.currency_id.round(tot_overdue)
            partner.followup_line_id = matched_level
            if tot_overdue > 0:
                needs_action = bool(
                    matched_level
                    and (not partner.followup_next_action_date or partner.followup_next_action_date <= today)
                )
                partner.followup_status = "in_need_of_action" if needs_action else "with_overdue_invoices"
            else:
                partner.followup_status = "no_action_needed"

    def _get_followup_open_amls(self):
        self.ensure_one()
        return self.env["account.move.line"].search(
            [
                ("partner_id", "=", self.id),
                ("company_id", "=", self.env.company.id),
                ("parent_state", "=", "posted"),
                ("account_id.account_type", "=", "asset_receivable"),
                ("reconciled", "=", False),
            ],
            order="date_maturity asc, id asc",
        )

    def action_print_followup_letter(self):
        return self.env.ref("ansis_account_followup.action_report_followup_letter").report_action(self, config=False)

    def action_open_manual_reminder(self):
        self.ensure_one()
        self._compute_followup_amounts()
        level = self.followup_line_id
        wiz = self.env["account_followup.manual_reminder"].create(
            {
                "partner_id": self.id,
                "followup_line_id": level.id if level else False,
                "email_recipient_ids": [(6, 0, [self.id])],
                "email": level.send_email if level else True,
                "create_activity": level.create_activity if level else False,
                "subject": _(
                    "Payment Reminder: %(level)s - %(partner)s",
                    level=level.name if level else _("Overdue Account"),
                    partner=self.name,
                ),
                "body": _(
                    "<p>Dear %(name)s,</p>"
                    "<p>Please review your overdue balance of <strong>%(overdue).2f %(curr)s</strong> "
                    "(Total Due: %(due).2f %(curr)s).</p>",
                    name=self.name,
                    overdue=self.total_overdue,
                    due=self.total_due,
                    curr=self.currency_id.name,
                ),
            }
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Send Payment Follow-up"),
            "res_model": "account_followup.manual_reminder",
            "res_id": wiz.id,
            "view_mode": "form",
            "target": "new",
        }

    def action_open_followup(self):
        self.ensure_one()
        report = self.env.ref("ansis_account_followup.followup_report")
        return {
            "type": "ir.actions.client",
            "name": _("Follow-up: %s", self.name),
            "tag": "ansis_account_report",
            "params": {
                "report_id": report.id,
                "options": {"selected_partner_ids": [self.id]},
            },
        }

    def execute_followup(self):
        today = fields.Date.context_today(self)
        sent_count = 0
        for partner in self:
            partner._compute_followup_amounts()
            if partner.total_overdue <= 0:
                continue
            level = partner.followup_line_id
            subject = _(
                "Payment Reminder: %(level)s - Total Overdue %(amt)s",
                level=level.name if level else _("Overdue Account"),
                amt=f"{partner.total_overdue:,.2f} {partner.currency_id.name}",
            )
            body = _(
                "<p>Dear %(name)s,</p>"
                "<p>This is a reminder that your account has an overdue balance of "
                "<strong>%(overdue).2f %(curr)s</strong> (Total Due: %(due).2f %(curr)s).</p>"
                "<p>Please arrange payment at your earliest convenience.</p>",
                name=partner.name,
                overdue=partner.total_overdue,
                due=partner.total_due,
                curr=partner.currency_id.name,
            )
            if (not level or level.send_email) and partner.email:
                if level and level.mail_template_id:
                    level.mail_template_id.send_mail(partner.id, force_send=False)
                else:
                    self.env["mail.mail"].create(
                        {
                            "subject": subject,
                            "body_html": body,
                            "email_to": partner.email,
                            "model": "res.partner",
                            "res_id": partner.id,
                        }
                    )

            partner.message_post(body=body, subject=subject)

            if level and level.create_activity:
                partner.activity_schedule(
                    "mail.mail_activity_data_todo",
                    summary=level.activity_summary or subject,
                    note=level.activity_note or body,
                    user_id=(partner.followup_responsible_id or self.env.user).id,
                    date_deadline=today,
                )

            next_gap = 7
            if level:
                next_levels = self.env["account_followup.followup.line"].search(
                    [("company_id", "=", self.env.company.id), ("delay", ">", level.delay)],
                    order="delay asc",
                    limit=1,
                )
                if next_levels:
                    next_gap = max(1, next_levels.delay - level.delay)
            partner.followup_next_action_date = today + timedelta(days=next_gap)
            sent_count += 1
        return sent_count

    @api.model
    def _cron_execute_followup(self):
        """Daily cron to send automatic payment follow-up reminders."""
        Aml = self.env["account.move.line"]
        company = self.env.company
        partner_ids = Aml.search(
            [
                ("company_id", "=", company.id),
                ("parent_state", "=", "posted"),
                ("account_id.account_type", "=", "asset_receivable"),
                ("reconciled", "=", False),
                ("amount_residual", ">", 0),
            ]
        ).mapped("partner_id")
        eligible = partner_ids.filtered(
            lambda p: (
                p.followup_reminder_type == "automatic"
                and p.followup_status == "in_need_of_action"
                and p.followup_line_id
                and p.followup_line_id.auto_execute
            )
        )
        if eligible:
            eligible.execute_followup()
        return len(eligible)


class AnsisFollowupReportHandler(models.AbstractModel):
    """Customer Follow-up & Statement Report Handler."""

    _name = "ansis.followup.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Customer Follow-up Report Handler"

    def _get_custom_buttons(self, report, options):
        return [
            {
                "key": "send_reminders",
                "name": _("Send Reminders"),
                "primary": True,
            }
        ]

    def _eligible_partner_ids(self, options):
        dom = [
            ("company_id", "in", options["company_ids"]),
            ("parent_state", "=", "posted"),
            ("account_id.account_type", "=", "asset_receivable"),
            ("reconciled", "=", False),
            ("partner_id", "!=", False),
        ]
        if options.get("selected_partner_ids"):
            dom.append(("partner_id", "in", options["selected_partner_ids"]))
        amls = self.env["account.move.line"].search(dom)
        return amls.mapped("partner_id")

    def _dynamic_lines_generator(self, report, options):
        today = (
            fields.Date.to_date(options["column_groups"][0].get("date_to"))
            if options["column_groups"][0].get("date_to")
            else fields.Date.context_today(self)
        )
        unfold_all = bool(options.get("unfold_all"))
        unfolded_set = set(options.get("unfolded_lines") or [])
        search_q = (options.get("search") or "").lower()

        partners = self._eligible_partner_ids(options).sorted(key=lambda p: (p.name or "").lower())
        lines = []
        tot_due = 0.0
        tot_overdue = 0.0

        for partner in partners:
            if search_q and search_q not in (partner.name or "").lower():
                continue
            partner._compute_followup_amounts()
            if partner.total_due <= 0 and partner.total_overdue <= 0:
                continue

            tot_due += partner.total_due
            tot_overdue += partner.total_overdue
            p_key = f"fu_partner:{partner.id}"
            is_unfolded = unfold_all or (p_key in unfolded_set)

            cols = []
            for c in options["columns"]:
                lbl = c["expression_label"]
                if lbl == "followup_level":
                    cols.append(self._make_str_col(partner.followup_line_id.name if partner.followup_line_id else "", c))
                elif lbl == "status":
                    cols.append(self._make_str_col(partner.followup_status, c))
                elif lbl == "date_maturity":
                    cols.append(self._make_str_col("", c))
                elif lbl == "total_due":
                    cols.append(self._make_col(report, partner.total_due, c, auditable=True))
                elif lbl == "total_overdue":
                    cols.append(self._make_col(report, partner.total_overdue, c, auditable=True))
                else:
                    cols.append(self._make_col(report, 0.0, c))

            lines.append(
                self._make_line(
                    p_key,
                    partner.name,
                    cols,
                    level=0,
                    unfoldable=True,
                    unfolded=is_unfolded,
                )
            )

            if is_unfolded:
                open_amls = self.env["account.move.line"].search(
                    [
                        ("partner_id", "=", partner.id),
                        ("company_id", "in", options["company_ids"]),
                        ("parent_state", "=", "posted"),
                        ("account_id.account_type", "=", "asset_receivable"),
                        ("reconciled", "=", False),
                    ],
                    order="date_maturity asc, id asc",
                )
                for aml in open_amls:
                    due_dt = aml.date_maturity or aml.date
                    is_od = bool(due_dt and due_dt < today and aml.amount_residual > 0)
                    sub_cols = []
                    for c in options["columns"]:
                        lbl = c["expression_label"]
                        if lbl == "followup_level":
                            sub_cols.append(self._make_str_col(aml.move_id.name or "", c))
                        elif lbl == "status":
                            sub_cols.append(self._make_str_col(_("Overdue") if is_od else _("Open"), c))
                        elif lbl == "date_maturity":
                            sub_cols.append(self._make_str_col(due_dt.isoformat() if due_dt else "", c))
                        elif lbl == "total_due":
                            sub_cols.append(self._make_col(report, aml.amount_residual, c))
                        elif lbl == "total_overdue":
                            sub_cols.append(self._make_col(report, aml.amount_residual if is_od else 0.0, c))
                        else:
                            sub_cols.append(self._make_col(report, 0.0, c))
                    lines.append(
                        self._make_line(
                            f"fu_aml:{aml.id}",
                            aml.move_id.name or aml.name or str(aml.id),
                            sub_cols,
                            level=1,
                            parent_id=p_key,
                        )
                    )

        tot_cols = []
        for c in options["columns"]:
            lbl = c["expression_label"]
            if lbl in ("followup_level", "status", "date_maturity"):
                tot_cols.append(self._make_str_col("", c))
            elif lbl == "total_due":
                tot_cols.append(self._make_col(report, tot_due, c))
            elif lbl == "total_overdue":
                tot_cols.append(self._make_col(report, tot_overdue, c))
            else:
                tot_cols.append(self._make_col(report, 0.0, c))
        lines.append(self._make_line("fu_total", _("Total"), tot_cols, level=0))
        return lines

    def _button_send_reminders(self, report, options):
        partners = self._eligible_partner_ids(options).filtered(
            lambda p: p.followup_status == "in_need_of_action"
        )
        missing_email = partners.filtered(lambda p: not p.email)
        if missing_email:
            ready = partners - missing_email
            wiz = self.env["account_followup.missing.information.wizard"].create(
                {
                    "partner_ids": [(6, 0, missing_email.ids)],
                    "ready_partner_ids": [(6, 0, ready.ids)],
                }
            )
            return {
                "type": "ir.actions.act_window",
                "name": _("Missing Follow-up Information"),
                "res_model": "account_followup.missing.information.wizard",
                "res_id": wiz.id,
                "view_mode": "form",
                "target": "new",
            }
        sent = partners.execute_followup()
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Follow-up Reminders"),
                "message": _("Processed follow-up reminders for %d customer(s).", sent),
                "type": "success",
            },
        }
