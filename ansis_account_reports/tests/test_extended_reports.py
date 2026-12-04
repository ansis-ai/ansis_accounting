# -*- coding: utf-8 -*-
from datetime import date

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestExtendedReports(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usd = cls.env.ref("base.USD")
        cls.usd.active = True
        if cls.env.company.currency_id == cls.usd:
            cls.foreign_curr = cls.env.ref("base.EUR")
            cls.foreign_curr.active = True
        else:
            cls.foreign_curr = cls.usd

        cls.def_prepay_acct = cls.env["account.account"].create(
            {
                "name": "Prepaid Expenses (ANSIS Reports Test)",
                "code": "149920",
                "account_type": "asset_prepayments",
            }
        )
        cls.def_rev_acct = cls.env["account.account"].create(
            {
                "name": "Deferred Revenue Liability (ANSIS Reports Test)",
                "code": "249920",
                "account_type": "liability_current",
            }
        )
        cls.fx_loss_acct = cls.env["account.account"].create(
            {
                "name": "Unrealized FX Loss (ANSIS Reports Test)",
                "code": "659920",
                "account_type": "expense",
            }
        )
        cls.fx_gain_acct = cls.env["account.account"].create(
            {
                "name": "Unrealized FX Gain (ANSIS Reports Test)",
                "code": "459920",
                "account_type": "income_other",
            }
        )

    def test_multicurrency_revaluation_report_and_wizard(self):
        comp = self.env.company
        comp.write(
            {
                "account_revaluation_journal_id": self.company_data["default_journal_misc"].id,
                "account_revaluation_expense_account_id": self.fx_loss_acct.id,
                "account_revaluation_income_account_id": self.fx_gain_acct.id,
            }
        )
        self.env["res.currency.rate"].search([("currency_id", "=", self.foreign_curr.id)]).unlink()
        self.env["res.currency.rate"].create(
            [
                {
                    "currency_id": self.foreign_curr.id,
                    "name": date(2025, 1, 1),
                    "rate": 2.0,
                    "company_id": comp.id,
                },
                {
                    "currency_id": self.foreign_curr.id,
                    "name": date(2025, 6, 30),
                    "rate": 1.0,
                    "company_id": comp.id,
                },
            ]
        )

        inv = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 5, 10),
            amounts=[200.0],
            taxes=[],
            currency=self.foreign_curr,
            post=True,
        )
        self.assertEqual(inv.state, "posted")

        rep = self.env.ref("ansis_account_reports.multicurrency_revaluation_report")
        fx_menu = self.env.ref("ansis_account_reports.menu_action_report_multicurrency_revaluation")
        self.assertEqual(
            fx_menu.parent_id,
            self.env.ref("account.account_reports_management_menu"),
        )
        info = self.env["account.report"].get_report_information(
            rep.id,
            {"date": {"filter": "custom", "date_to": "2025-06-30"}, "unfold_all": True},
        )
        curr_row = next(l for l in info["lines"] if l["id"] == f"fx_curr:{self.foreign_curr.id}")
        by_lbl = {c["expression_label"]: c["no_format"] for c in curr_row["columns"]}
        self.assertAlmostEqual(by_lbl["balance_currency"], 200.0, places=2)
        self.assertAlmostEqual(by_lbl["balance_operation"], 100.0, places=2)
        self.assertAlmostEqual(by_lbl["balance_current"], 200.0, places=2)
        self.assertAlmostEqual(by_lbl["adjustment"], 100.0, places=2)

        wiz_act = rep.action_custom_button(info["options"], "create_adjustment")
        wiz = self.env[wiz_act["res_model"]].browse(wiz_act["res_id"])
        self.assertAlmostEqual(wiz.total_adjustment, 100.0, places=2)
        res_act = wiz.create_entries()
        moves = self.env["account.move"].search(res_act["domain"])
        self.assertEqual(len(moves), 2)
        self.assertTrue(all(m.state == "posted" for m in moves))
        self.assertIn(date(2025, 6, 30), moves.mapped("date"))
        self.assertIn(date(2025, 7, 1), moves.mapped("date"))

    def test_journal_audit_executive_summary_and_analytic_filter(self):
        plan = self.env["account.analytic.plan"].create({"name": "ANSIS Reports Test Plan"})
        aa_1 = self.env["account.analytic.account"].create({"name": "Project Alpha", "plan_id": plan.id})
        aa_2 = self.env["account.analytic.account"].create({"name": "Project Beta", "plan_id": plan.id})

        inv_a = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 4, 15),
            amounts=[400.0],
            taxes=[],
            post=False,
        )
        inv_a.invoice_line_ids.write({"analytic_distribution": {str(aa_1.id): 100}})
        inv_a.action_post()

        inv_b = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 4, 20),
            amounts=[600.0],
            taxes=[],
            post=False,
        )
        inv_b.invoice_line_ids.write({"analytic_distribution": {str(aa_2.id): 100}})
        inv_b.action_post()

        Report = self.env["account.report"]
        opts = {"date": {"filter": "custom", "date_from": "2025-04-01", "date_to": "2025-04-30"}, "unfold_all": True}

        ja = self.env.ref("ansis_account_reports.journal_audit_report")
        ja_info = Report.get_report_information(ja.id, opts)
        sj_id = self.company_data["default_journal_sale"].id
        sj_row = next(l for l in ja_info["lines"] if l["id"] == f"ja_journal:{sj_id}")
        self.assertAlmostEqual(sj_row["columns"][5]["no_format"], sj_row["columns"][6]["no_format"], places=2)
        self.assertTrue(any(l["id"].startswith("ja_aml:") for l in ja_info["lines"]))

        ex = self.env.ref("ansis_account_reports.executive_summary_report")
        ex_info = Report.get_report_information(ex.id, opts)
        inc_line = next(l for l in ex_info["lines"] if l.get("code") == "EXEC_INC")
        self.assertGreaterEqual(inc_line["columns"][0]["no_format"], 1000.0)

        pl = self.env.ref("ansis_account_reports.profit_and_loss_report")
        pl_a = Report.get_report_information(
            pl.id,
            {**opts, "analytic_account_ids": [aa_1.id]},
        )
        op_inc_a = next(l for l in pl_a["lines"] if l.get("code") == "PL_OP_INC")
        self.assertAlmostEqual(op_inc_a["columns"][0]["no_format"], 400.0, places=2)

    def test_deferred_revenue_and_expense_on_validation_and_manual(self):
        comp = self.env.company
        comp.write(
            {
                "deferred_journal_id": self.company_data["default_journal_misc"].id,
                "deferred_expense_account_id": self.def_prepay_acct.id,
                "deferred_revenue_account_id": self.def_rev_acct.id,
                "generate_deferred_revenue_entries_method": "on_validation",
                "generate_deferred_expense_entries_method": "manual",
                "deferred_amount_computation": "month",
            }
        )

        inv = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 1, 5),
            amounts=[1200.0],
            taxes=[],
            post=False,
        )
        inv.invoice_line_ids.write(
            {
                "deferred_start_date": date(2025, 1, 1),
                "deferred_end_date": date(2025, 3, 31),
            }
        )
        inv.action_post()
        self.assertEqual(len(inv.deferred_move_ids), 4)
        self.assertTrue(all(m.state == "posted" for m in inv.deferred_move_ids))

        Report = self.env["account.report"]
        def_rev = self.env.ref("ansis_account_reports.deferred_revenue_report")
        rev_info = Report.get_report_information(
            def_rev.id,
            {"date": {"filter": "custom", "date_from": "2025-02-01", "date_to": "2025-02-28"}, "unfold_all": True},
        )
        tot_rev = next(l for l in rev_info["lines"] if l["id"] == "def_total")
        by_lbl = {c["expression_label"]: c["no_format"] for c in tot_rev["columns"]}
        self.assertAlmostEqual(by_lbl["total"], 1200.0, places=2)
        self.assertAlmostEqual(by_lbl["before"], 400.0, places=2)
        self.assertAlmostEqual(by_lbl["current"], 400.0, places=2)
        self.assertAlmostEqual(by_lbl["later"], 400.0, places=2)

        comp.deferred_amount_computation = "day"
        bill = self.init_invoice(
            "in_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 1, 5),
            amounts=[610.0],
            taxes=[],
            post=False,
        )
        bill.invoice_line_ids.write(
            {
                "deferred_start_date": date(2025, 1, 1),
                "deferred_end_date": date(2025, 3, 2),
            }
        )
        bill.action_post()
        self.assertEqual(len(bill.deferred_move_ids), 0)

        def_exp = self.env.ref("ansis_account_reports.deferred_expense_report")
        exp_opts = {"date": {"filter": "custom", "date_from": "2025-02-01", "date_to": "2025-02-28"}, "unfold_all": True}
        exp_info = Report.get_report_information(def_exp.id, exp_opts)
        tot_exp = next(l for l in exp_info["lines"] if l["id"] == "def_total")
        exp_lbl = {c["expression_label"]: c["no_format"] for c in tot_exp["columns"]}
        self.assertAlmostEqual(exp_lbl["total"], 610.0, places=2)
        self.assertAlmostEqual(exp_lbl["before"], 310.0, places=2)
        self.assertAlmostEqual(exp_lbl["current"], 280.0, places=2)
        self.assertAlmostEqual(exp_lbl["later"], 20.0, places=2)

        def_exp.action_custom_button(exp_info["options"], "generate_entries")
        bill.invalidate_recordset(["deferred_move_ids"])
        self.assertEqual(len(bill.deferred_move_ids), 4)

    def test_scheduled_report_send(self):
        self.partner_a.email = "board@example.com"
        pl = self.env.ref("ansis_account_reports.profit_and_loss_report")
        sched = self.env["ansis.account.report.schedule"].create(
            {
                "name": "Monthly P&L",
                "report_id": pl.id,
                "recipient_ids": [Command.set([self.partner_a.id])],
                "export_format": "both",
                "date_preset": "this_month",
                "interval_type": "monthly",
            }
        )
        mails = sched.with_context(force_report_rendering=True).action_send_now()
        self.assertEqual(len(mails), 1)
        self.assertEqual(len(mails.attachment_ids), 2)
        self.assertTrue(bool(sched.last_run_at))

    def test_financial_budgets_in_profit_and_loss(self):
        comp = self.env.company
        inc_acct = self.company_data["default_account_revenue"]
        exp_acct = self.company_data["default_account_expense"]

        self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 3, 10),
            amounts=[800.0],
            taxes=[],
            post=True,
        )

        budget = self.env["account.report.budget"].create(
            {
                "name": "FY25 Target Budget",
                "company_id": comp.id,
                "item_ids": [
                    Command.create({"account_id": inc_acct.id, "date": date(2025, 3, 15), "amount": 1000.0}),
                    Command.create({"account_id": exp_acct.id, "date": date(2025, 3, 15), "amount": 300.0}),
                ],
            }
        )

        pl = self.env.ref("ansis_account_reports.profit_and_loss_report")
        info = self.env["account.report"].get_report_information(
            pl.id,
            {
                "date": {"filter": "custom", "date_from": "2025-03-01", "date_to": "2025-03-31"},
                "selected_budget_ids": [budget.id],
                "unfold_all": True,
            },
        )
        net_row = next(l for l in info["lines"] if l.get("code") == "PL_NET")
        by_grp = {c["column_group_key"]: c["no_format"] for c in net_row["columns"]}
        self.assertAlmostEqual(by_grp["period_0"], 800.0, places=2)
        self.assertAlmostEqual(by_grp[f"budget_{budget.id}"], 700.0, places=2)

    def test_multicompany_multicurrency_consolidation(self):
        main_comp = self.env.company
        self.env["res.currency.rate"].search([("currency_id", "=", self.foreign_curr.id)]).unlink()
        self.env["res.currency.rate"].create(
            {
                "currency_id": self.foreign_curr.id,
                "name": date(2025, 1, 1),
                "rate": 2.0,
                "company_id": main_comp.id,
            }
        )
        sub_comp = self.env["res.company"].create(
            {
                "name": "ANSIS Subsidiary FX",
                "currency_id": self.foreign_curr.id,
            }
        )
        sub_journal = self.env["account.journal"].with_company(sub_comp).create(
            {
                "name": "Sub Misc",
                "code": "SUBM",
                "type": "general",
                "company_id": sub_comp.id,
            }
        )
        sub_cash = self.env["account.account"].create(
            {
                "name": "Sub Cash",
                "code": "109950",
                "account_type": "asset_cash",
                "company_ids": [Command.set([sub_comp.id])],
            }
        )
        sub_inc = self.env["account.account"].create(
            {
                "name": "Sub Income",
                "code": "409950",
                "account_type": "income",
                "company_ids": [Command.set([sub_comp.id])],
            }
        )
        sub_move = self.env["account.move"].with_company(sub_comp).create(
            {
                "move_type": "entry",
                "date": date(2025, 5, 15),
                "journal_id": sub_journal.id,
                "company_id": sub_comp.id,
                "line_ids": [
                    Command.create({"name": "Sub Receipt", "account_id": sub_cash.id, "debit": 200.0, "credit": 0.0}),
                    Command.create({"name": "Sub Sales", "account_id": sub_inc.id, "debit": 0.0, "credit": 200.0}),
                ],
            }
        )
        sub_move.action_post()

        self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 5, 10),
            amounts=[500.0],
            taxes=[],
            post=True,
        )

        pl = self.env.ref("ansis_account_reports.profit_and_loss_report")
        info = self.env["account.report"].get_report_information(
            pl.id,
            {
                "company_ids": [main_comp.id, sub_comp.id],
                "date": {"filter": "custom", "date_from": "2025-05-01", "date_to": "2025-05-31"},
            },
        )
        op_inc = next(l for l in info["lines"] if l.get("code") == "PL_OP_INC")
        # 500 (main) + 200 / 2.0 (sub converted at rate 2.0) = 600.0
        self.assertAlmostEqual(op_inc["columns"][0]["no_format"], 600.0, places=2)

    def test_tax_carryover_and_deadline_reminder(self):
        comp = self.env.company
        comp.write({"account_tax_periodicity": "monthly", "account_tax_periodicity_reminder_day": 10})

        rep = self.env["account.report"].create(
            {
                "name": "Carryover Tax Test Report",
                "filter_date_range": True,
                "column_ids": [
                    Command.create({"name": "Balance", "expression_label": "balance", "figure_type": "monetary"}),
                ],
            }
        )
        target_line = self.env["account.report.line"].create(
            {
                "report_id": rep.id,
                "name": "Credit Carried In",
                "code": "TAX_CARRY_IN",
                "expression_ids": [
                    Command.create({"label": "_applied_carryover_balance", "engine": "external", "formula": "sum", "date_scope": "strict_range"}),
                ],
            }
        )
        self.env["account.report.line"].create(
            {
                "report_id": rep.id,
                "name": "Tax Credit Source",
                "code": "TAX_SRC",
                "expression_ids": [
                    Command.create(
                        {
                            "label": "_carryover_credit",
                            "engine": "domain",
                            "formula": "[('account_id.account_type', '=', 'income')]",
                            "subformula": "-sum",
                            "date_scope": "strict_range",
                            "carryover_target": f"{target_line.code}._applied_carryover_balance",
                        }
                    ),
                ],
            }
        )
        self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 2, 10),
            amounts=[250.0],
            taxes=[],
            post=True,
        )

        # Create Tax Closing Entry & trigger carryover + deadline reminder activity
        bill = self.init_invoice(
            "in_invoice",
            partner=self.partner_b,
            invoice_date=date(2025, 2, 12),
            amounts=[100.0],
            taxes=self.company_data["default_tax_purchase"],
            post=True,
        )
        self.assertEqual(bill.state, "posted")
        wiz = self.env["account.tax.closing.wizard"].create(
            {
                "company_id": comp.id,
                "date_from": date(2025, 2, 1),
                "date_to": date(2025, 2, 28),
                "report_id": rep.id,
                "schedule_next_reminder": True,
                "update_tax_lock_date": False,
            }
        )
        wiz.action_create_closing_entry()

        ext_val = self.env["account.report.external.value"].search(
            [
                ("target_report_expression_id.report_line_id", "=", target_line.id),
                ("company_id", "=", comp.id),
                ("date", "=", date(2025, 3, 1)),
            ],
            limit=1,
        )
        self.assertTrue(ext_val.exists())
        self.assertAlmostEqual(ext_val.value, 250.0, places=2)
        self.assertTrue(bool(comp.account_tax_next_activity_date))
        acts = self.env["mail.activity"].search(
            [("res_model", "=", "res.partner"), ("res_id", "=", comp.partner_id.id)]
        )
        self.assertTrue(bool(acts))
