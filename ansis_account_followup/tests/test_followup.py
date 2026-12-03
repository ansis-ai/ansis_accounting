# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestFollowup(AccountTestInvoicingCommon):
    def test_payment_followups_and_cron(self):
        today = fields.Date.context_today(self.env["account.move"])
        FollowupLine = self.env["account_followup.followup.line"]
        if not FollowupLine.search([("company_id", "=", self.env.company.id)]):
            FollowupLine.create(
                [
                    {"name": "First Reminder", "delay": 15, "auto_execute": True, "company_id": self.env.company.id},
                    {"name": "Second Reminder", "delay": 30, "auto_execute": True, "company_id": self.env.company.id},
                    {"name": "Final Notice", "delay": 60, "auto_execute": False, "company_id": self.env.company.id},
                ]
            )
        due_dt = today - timedelta(days=40)
        self.partner_a.write(
            {
                "email": "customer_a@example.com",
                "followup_reminder_type": "automatic",
                "followup_next_action_date": False,
            }
        )
        inv = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=due_dt,
            amounts=[500.0],
            taxes=[],
            post=False,
        )
        inv.write({"invoice_payment_term_id": False, "invoice_date_due": due_dt})
        inv.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable").write(
            {"date_maturity": due_dt}
        )
        inv.action_post()

        self.partner_a.invalidate_recordset()
        self.assertGreaterEqual(self.partner_a.total_overdue, 500.0)
        self.assertEqual(self.partner_a.followup_line_id.delay, 30)
        self.assertEqual(self.partner_a.followup_status, "in_need_of_action")

        fu_rep = self.env.ref("ansis_account_followup.followup_report")
        fu_info = self.env["account.report"].get_report_information(
            fu_rep.id,
            {"selected_partner_ids": [self.partner_a.id], "unfold_all": True},
        )
        self.assertTrue(any(l["id"] == f"fu_partner:{self.partner_a.id}" for l in fu_info["lines"]))

        processed = self.env["res.partner"]._cron_execute_followup()
        self.assertGreaterEqual(processed, 1)
        self.assertTrue(self.partner_a.followup_next_action_date > today)
        self.assertEqual(self.partner_a.followup_status, "with_overdue_invoices")

    def test_manual_reminder_missing_info_and_pdf_letter(self):
        today = fields.Date.context_today(self.env["account.move"])
        FollowupLine = self.env["account_followup.followup.line"]
        if not FollowupLine.search([("company_id", "=", self.env.company.id)]):
            FollowupLine.create(
                {"name": "First Reminder", "delay": 15, "auto_execute": True, "company_id": self.env.company.id}
            )
        due_dt = today - timedelta(days=20)

        # Partner without email triggers Missing Information Wizard when sending from report
        self.partner_b.write({"email": False, "followup_next_action_date": False})
        inv_b = self.init_invoice(
            "out_invoice",
            partner=self.partner_b,
            invoice_date=due_dt,
            amounts=[300.0],
            taxes=[],
            post=False,
        )
        inv_b.write({"invoice_payment_term_id": False, "invoice_date_due": due_dt})
        inv_b.line_ids.filtered(lambda l: l.account_id.account_type == "asset_receivable").write(
            {"date_maturity": due_dt}
        )
        inv_b.action_post()

        fu_rep = self.env.ref("ansis_account_followup.followup_report")
        act = fu_rep.action_custom_button(
            fu_rep.get_options({"selected_partner_ids": [self.partner_b.id]}),
            "send_reminders",
        )
        self.assertEqual(act["res_model"], "account_followup.missing.information.wizard")

        # Give partner_b an email, open Manual Reminder Wizard & print Follow-up Letter PDF
        self.partner_b.email = "ap_b@example.com"
        wiz_act = self.partner_b.action_open_manual_reminder()
        wiz = self.env[wiz_act["res_model"]].browse(wiz_act["res_id"])
        wiz.write({"email": True, "print_letter": True})
        pdf_act = wiz.process_followup()
        self.assertEqual(pdf_act["type"], "ir.actions.report")

        pdf_bytes, _ext = self.env.ref("ansis_account_followup.action_report_followup_letter").with_context(
            force_report_rendering=True
        )._render_qweb_pdf(
            "ansis_account_followup.action_report_followup_letter",
            res_ids=[self.partner_b.id],
        )
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
