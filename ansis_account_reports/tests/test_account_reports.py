# -*- coding: utf-8 -*-
from datetime import date, timedelta

from odoo import Command
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestAccountReports(AccountTestInvoicingCommon):

    def _post_sample_activity(self):
        inv = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 6, 5),
            amounts=[1000.0],
            taxes=[self.tax_sale_a],
            post=True,
        )
        bill = self.init_invoice(
            "in_invoice",
            partner=self.partner_b,
            invoice_date=date(2025, 6, 10),
            amounts=[400.0],
            taxes=[self.tax_purchase_a],
            post=True,
        )
        return inv, bill

    def test_balance_sheet_and_profit_and_loss(self):
        self._post_sample_activity()
        Report = self.env["account.report"]

        pl_report = self.env.ref("ansis_account_reports.profit_and_loss_report")
        pl_info = Report.get_report_information(
            pl_report.id,
            {
                "date": {
                    "filter": "custom",
                    "date_from": "2025-06-01",
                    "date_to": "2025-06-30",
                },
                "unfold_all": True,
            },
        )
        lines_by_code = {l["code"]: l for l in pl_info["lines"] if l.get("code")}
        self.assertAlmostEqual(lines_by_code["PL_OP_INC"]["columns"][0]["no_format"], 1000.0, places=2)
        self.assertAlmostEqual(lines_by_code["PL_OP_EXP"]["columns"][0]["no_format"], 400.0, places=2)
        self.assertAlmostEqual(lines_by_code["PL_NET"]["columns"][0]["no_format"], 600.0, places=2)
        # Unfold all expands account_id groupby lines under Operating Income
        self.assertTrue(
            any(l.get("groupby_field") == "account_id" for l in pl_info["lines"])
        )

        bs_report = self.env.ref("ansis_account_reports.balance_sheet_report")
        bs_info = Report.get_report_information(
            bs_report.id,
            {"date": {"filter": "custom", "date_to": "2025-06-30"}},
        )
        bs_by_code = {l["code"]: l for l in bs_info["lines"] if l.get("code")}
        assets = bs_by_code["BS_ASSETS"]["columns"][0]["no_format"]
        liab_eq = bs_by_code["BS_LE"]["columns"][0]["no_format"]
        self.assertAlmostEqual(assets, liab_eq, places=2)
        self.assertAlmostEqual(bs_by_code["BS_CYE"]["columns"][0]["no_format"], 600.0, places=2)

    def test_all_expression_engines(self):
        inv, _bill = self._post_sample_activity()
        tag_plus = self.env["account.account.tag"].create(
            {"name": "+TEST_BOX_1", "applicability": "taxes", "tax_negate": False}
        )
        rev_line = inv.line_ids.filtered(
            lambda l: l.account_id == self.company_data["default_account_revenue"]
        )[:1]
        rev_line.write({"tax_tag_ids": [Command.link(tag_plus.id)], "tax_tag_invert": True})

        rev_code = self.company_data["default_account_revenue"].code
        exp_code = self.company_data["default_account_expense"].code

        custom_report = self.env["account.report"].create(
            {
                "name": "Engine Verification Report",
                "filter_date_range": True,
                "column_ids": [
                    Command.create(
                        {
                            "name": "Amount",
                            "expression_label": "balance",
                            "figure_type": "monetary",
                        }
                    )
                ],
                "line_ids": [
                    Command.create(
                        {
                            "name": "Tax Tag Line",
                            "code": "ENG_TAG",
                            "expression_ids": [
                                Command.create(
                                    {
                                        "label": "balance",
                                        "engine": "tax_tags",
                                        "formula": "TEST_BOX_1",
                                    }
                                )
                            ],
                        }
                    ),
                    Command.create(
                        {
                            "name": "Account Codes Line",
                            "code": "ENG_ACC",
                            "expression_ids": [
                                Command.create(
                                    {
                                        "label": "balance",
                                        "engine": "account_codes",
                                        "formula": f"{rev_code[:3]}\\{exp_code}",
                                        "subformula": "-sum",
                                    }
                                )
                            ],
                        }
                    ),
                    Command.create(
                        {
                            "name": "External Value Line",
                            "code": "ENG_EXT",
                            "expression_ids": [
                                Command.create(
                                    {
                                        "label": "balance",
                                        "engine": "external",
                                        "formula": "manual_adj",
                                    }
                                )
                            ],
                        }
                    ),
                    Command.create(
                        {
                            "name": "Aggregated Total",
                            "code": "ENG_TOT",
                            "expression_ids": [
                                Command.create(
                                    {
                                        "label": "balance",
                                        "engine": "aggregation",
                                        "formula": "ENG_TAG.balance + ENG_EXT.balance",
                                    }
                                )
                            ],
                        }
                    ),
                ],
            }
        )
        ext_expr = custom_report.line_ids.filtered(lambda l: l.code == "ENG_EXT").expression_ids
        self.env["account.report.external.value"].create(
            {
                "name": "Adjustment",
                "value": 250.0,
                "date": date(2025, 6, 15),
                "company_id": self.company_data["company"].id,
                "target_report_expression_id": ext_expr.id,
            }
        )

        info = self.env["account.report"].get_report_information(
            custom_report.id,
            {"date": {"filter": "custom", "date_from": "2025-06-01", "date_to": "2025-06-30"}},
        )
        by_code = {l["code"]: l["columns"][0]["no_format"] for l in info["lines"]}
        self.assertAlmostEqual(by_code["ENG_TAG"], 1000.0, places=2)
        self.assertAlmostEqual(by_code["ENG_EXT"], 250.0, places=2)
        self.assertAlmostEqual(by_code["ENG_TOT"], 1250.0, places=2)
        self.assertAlmostEqual(by_code["ENG_ACC"], 1000.0, places=2)

    def test_trial_balance_and_general_ledger(self):
        self._post_sample_activity()
        Report = self.env["account.report"]
        opts = {
            "date": {"filter": "custom", "date_from": "2025-06-01", "date_to": "2025-06-30"},
            "unfold_all": True,
        }

        tb = self.env.ref("ansis_account_reports.trial_balance_report")
        tb_info = Report.get_report_information(tb.id, opts)
        tot_row = next(l for l in tb_info["lines"] if l["id"] == "tb_total")
        p_deb = tot_row["columns"][2]["no_format"]
        p_cred = tot_row["columns"][3]["no_format"]
        self.assertGreater(p_deb, 0.0)
        self.assertAlmostEqual(p_deb, p_cred, places=2)

        gl = self.env.ref("ansis_account_reports.general_ledger_report")
        gl_info = Report.get_report_information(gl.id, opts)
        self.assertTrue(any(l["id"].startswith("gl_aml:") for l in gl_info["lines"]))

    def test_partner_ledger_and_aged_partner_balance(self):
        as_of = date(2025, 6, 30)
        # Current + 45 days overdue invoices for partner_a
        inv_cur = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=as_of - timedelta(days=5),
            amounts=[200.0],
            taxes=[],
            post=False,
        )
        inv_cur.write(
            {
                "invoice_payment_term_id": False,
                "invoice_date_due": as_of + timedelta(days=10),
            }
        )
        inv_cur.line_ids.filtered(
            lambda l: l.account_id.account_type == "asset_receivable"
        ).write({"date_maturity": as_of + timedelta(days=10)})
        inv_cur.action_post()

        inv_old = self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=as_of - timedelta(days=45),
            amounts=[350.0],
            taxes=[],
            post=False,
        )
        inv_old.write(
            {
                "invoice_payment_term_id": False,
                "invoice_date_due": as_of - timedelta(days=45),
            }
        )
        inv_old.line_ids.filtered(
            lambda l: l.account_id.account_type == "asset_receivable"
        ).write({"date_maturity": as_of - timedelta(days=45)})
        inv_old.action_post()

        Report = self.env["account.report"]
        pl = self.env.ref("ansis_account_reports.partner_ledger_report")
        pl_info = Report.get_report_information(
            pl.id,
            {"date": {"filter": "custom", "date_from": "2025-01-01", "date_to": "2025-06-30"}},
        )
        self.assertTrue(any(l["id"] == f"pl_partner:{self.partner_a.id}" for l in pl_info["lines"]))

        ar = self.env.ref("ansis_account_reports.aged_receivable_report")
        ar_info = Report.get_report_information(
            ar.id,
            {"date": {"filter": "custom", "date_to": "2025-06-30"}, "unfold_all": True},
        )
        p_row = next(l for l in ar_info["lines"] if l["id"] == f"aged_p:{self.partner_a.id}")
        # Period0 = Not Due (200), Period2 = 31-60 days (350), Total = 550
        by_lbl = {c["expression_label"]: c["no_format"] for c in p_row["columns"]}
        self.assertAlmostEqual(by_lbl["period0"], 200.0, places=2)
        self.assertAlmostEqual(by_lbl["period2"], 350.0, places=2)
        self.assertAlmostEqual(by_lbl["total"], 550.0, places=2)

    def test_cash_flow_and_bank_reconciliation_report(self):
        self.env["account.bank.statement.line"].create(
            {
                "journal_id": self.company_data["default_journal_bank"].id,
                "date": date(2025, 6, 12),
                "payment_ref": "Bank Deposit",
                "amount": 500.0,
            }
        )
        Report = self.env["account.report"]
        cf = self.env.ref("ansis_account_reports.cash_flow_report")
        cf_info = Report.get_report_information(
            cf.id,
            {"date": {"filter": "custom", "date_from": "2025-06-01", "date_to": "2025-06-30"}},
        )
        cf_closing = next(l for l in cf_info["lines"] if l["id"] == "cf_closing")
        self.assertAlmostEqual(cf_closing["columns"][0]["no_format"], 500.0, places=2)

        br = self.env.ref("ansis_account_reports.bank_reconciliation_report")
        br_info = Report.get_report_information(
            br.id,
            {"date": {"filter": "custom", "date_to": "2025-06-30"}},
        )
        self.assertTrue(
            any(l["id"] == f"bank_rec_j:{self.company_data['default_journal_bank'].id}" for l in br_info["lines"])
        )

    def test_generic_tax_report_and_tax_closing_wizard(self):
        self._post_sample_activity()
        Report = self.env["account.report"]
        tax_rep = self.env.ref("account.generic_tax_report")
        info = Report.get_report_information(
            tax_rep.id,
            {"date": {"filter": "custom", "date_from": "2025-06-01", "date_to": "2025-06-30"}},
        )
        self.assertTrue(any(l["id"].startswith("tax_id:") for l in info["lines"]))

        wiz = self.env["account.tax.closing.wizard"].create(
            {
                "company_id": self.company_data["company"].id,
                "date_from": date(2025, 6, 1),
                "date_to": date(2025, 6, 30),
                "update_tax_lock_date": True,
            }
        )
        self.assertNotEqual(wiz.net_tax_amount, 0.0)
        res = wiz.action_create_closing_entry()
        self.assertEqual(res["res_model"], "account.move")
        self.assertEqual(self.company_data["company"].tax_lock_date, date(2025, 6, 30))

    def test_annotations_drilldown_and_xlsx_pdf_export(self):
        self._post_sample_activity()
        Report = self.env["account.report"]
        pl = self.env.ref("ansis_account_reports.profit_and_loss_report")
        opts = pl.get_options(
            {"date": {"filter": "custom", "date_from": "2025-06-01", "date_to": "2025-06-30"}}
        )

        # Save & retrieve annotation
        op_inc_line = pl.line_ids.filtered(lambda l: l.code == "PL_OP_INC")[:1]
        ann = Report.save_annotation(pl.id, f"line:{op_inc_line.id}", "2025-06-30", "Verified Q2 sales")
        info = Report.get_report_information(pl.id, opts)
        self.assertIn(f"line:{op_inc_line.id}", info["annotations"])
        self.assertEqual(info["annotations"][f"line:{op_inc_line.id}"][0]["text"], "Verified Q2 sales")
        Report.delete_annotation(ann["id"])

        # Audit drill-down
        audit_act = pl.open_audit_action(opts, f"line:{op_inc_line.id}", "period_0", "balance")
        self.assertEqual(audit_act["res_model"], "account.move.line")
        self.assertGreater(self.env["account.move.line"].search_count(audit_act["domain"]), 0)

        # XLSX export
        xlsx_bytes = pl.export_to_xlsx(opts)
        self.assertTrue(xlsx_bytes.startswith(b"PK\x03\x04"))

        # PDF export (Odoo test_enable falls back to QWeb HTML unless force_report_rendering=True)
        pdf_bytes = pl.export_to_pdf(opts)
        self.assertTrue(
            pdf_bytes.startswith(b"%PDF") or b"Profit and Loss" in pdf_bytes
        )

    def test_open_general_ledger_from_account_row(self):
        self._post_sample_activity()
        Report = self.env["account.report"]
        bs_report = self.env.ref("ansis_account_reports.balance_sheet_report")
        bs_info = Report.get_report_information(
            bs_report.id,
            {"date": {"filter": "custom", "date_to": "2025-06-30"}, "unfold_all": True},
        )
        acc_lines = [l for l in bs_info["lines"] if l.get("account_id")]
        self.assertTrue(acc_lines)

        target_account_id = acc_lines[0]["account_id"]
        act = Report.open_general_ledger_for_account(bs_info["options"], target_account_id)
        self.assertEqual(act["type"], "ir.actions.client")
        self.assertEqual(act["tag"], "ansis_account_report")
        gl_opts = act["params"]["options"]
        self.assertEqual(gl_opts["selected_account_ids"], [target_account_id])
        self.assertEqual(gl_opts["unfolded_lines"], [f"gl_acc:{target_account_id}"])

        gl_info = Report.get_report_information(act["params"]["report_id"], gl_opts)
        self.assertEqual(gl_info["custom_handler_model_name"], "ansis.general.ledger.report.handler")
        gl_acc_rows = [l for l in gl_info["lines"] if l["id"].startswith("gl_acc:")]
        self.assertEqual(len(gl_acc_rows), 1)
        self.assertEqual(gl_acc_rows[0]["account_id"], target_account_id)
        self.assertTrue(gl_acc_rows[0]["unfolded"])
        self.assertTrue(any(l["id"].startswith("gl_aml:") for l in gl_info["lines"]))

    def test_get_account_ledger_lines_pagination(self):
        self._post_sample_activity()
        # Post a second dated invoice to ensure >=2 receivable ledger entries for pagination
        self.init_invoice(
            "out_invoice",
            partner=self.partner_a,
            invoice_date=date(2025, 6, 20),
            amounts=[250.0],
            taxes=[],
            post=True,
        )
        Report = self.env["account.report"]
        bs_report = self.env.ref("ansis_account_reports.balance_sheet_report")
        bs_opts = {"date": {"filter": "custom", "date_to": "2025-06-30"}}
        rec_acct = self.company_data["default_account_receivable"]

        page1 = Report.get_account_ledger_lines(bs_report.id, bs_opts, rec_acct.id, limit=1, offset=0)
        page2 = Report.get_account_ledger_lines(bs_report.id, bs_opts, rec_acct.id, limit=1, offset=1)

        self.assertGreaterEqual(page1["total_count"], 2)
        self.assertEqual(len(page1["lines"]), 1)
        self.assertEqual(len(page2["lines"]), 1)
        self.assertNotEqual(page1["lines"][0]["id"], page2["lines"][0]["id"])
        self.assertGreaterEqual(page1["lines"][0]["date"], page2["lines"][0]["date"])
        self.assertTrue(page1["lines"][0]["move_id"])
        self.assertTrue(page1["lines"][0]["move_name"])
