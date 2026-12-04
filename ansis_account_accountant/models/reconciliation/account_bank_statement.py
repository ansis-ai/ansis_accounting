# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError


class AccountBankStatement(models.Model):
    _inherit = "account.bank.statement"

    def action_open_statement_lines(self):
        """Open this statement's transactions in the Enterprise-style statement line list view."""
        self.ensure_one()
        if self.journal_id:
            return self.journal_id.action_open_bank_transactions(statement_id=self.id)

        list_view = self.env.ref("ansis_account_accountant.view_bank_statement_line_list_ansis")
        form_view = self.env.ref("ansis_account_accountant.view_bank_statement_line_form_ansis")
        search_view = self.env.ref("ansis_account_accountant.view_bank_statement_line_search_ansis")
        return {
            "type": "ir.actions.act_window",
            "name": self.name or _("Bank Transactions"),
            "res_model": "account.bank.statement.line",
            "view_mode": "list,form",
            "views": [(list_view.id, "list"), (form_view.id, "form")],
            "search_view_id": [search_view.id, "search"],
            "domain": [("statement_id", "=", self.id)],
            "context": {"default_statement_id": self.id},
        }

    def action_open_statement_form(self):
        """Open the cleaned bank statement form view."""
        self.ensure_one()
        form_view = self.env.ref("ansis_account_accountant.view_bank_statement_form_ansis")
        return {
            "type": "ir.actions.act_window",
            "name": self.name or _("Bank Statement"),
            "res_model": "account.bank.statement",
            "res_id": self.id,
            "view_mode": "form",
            "views": [(form_view.id, "form")],
            "target": "current",
        }

    def action_open_reconcile(self):
        """Jump into the interactive Bank Reconciliation workspace filtered to this statement."""
        self.ensure_one()
        if not self.journal_id:
            raise UserError(_("This bank statement is not linked to a journal."))
        return self.journal_id.action_open_reconcile(statement_id=self.id)


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    def _resolve_target_journal(self):
        """Resolve a bank/cash/credit journal from the recordset or action context."""
        if self[:1].journal_id:
            return self[:1].journal_id

        ctx = self.env.context
        Journal = self.env["account.journal"]
        if ctx.get("default_journal_id"):
            journal = Journal.browse(int(ctx["default_journal_id"])).exists()
            if journal:
                return journal

        if ctx.get("default_statement_id"):
            stmt = self.env["account.bank.statement"].browse(int(ctx["default_statement_id"])).exists()
            if stmt and stmt.journal_id:
                return stmt.journal_id

        for term in ctx.get("active_domain") or []:
            if not isinstance(term, (list, tuple)) or len(term) != 3:
                continue
            field_name, op, val = term
            if op == "=" and isinstance(val, int):
                if field_name == "journal_id":
                    journal = Journal.browse(val).exists()
                    if journal:
                        return journal
                elif field_name == "statement_id":
                    stmt = self.env["account.bank.statement"].browse(val).exists()
                    if stmt and stmt.journal_id:
                        return stmt.journal_id

        journal = Journal.search(
            [
                ("company_id", "in", self.env.companies.ids),
                ("type", "in", ("bank", "cash", "credit")),
            ],
            limit=1,
        )
        if not journal:
            raise UserError(_("No bank, cash, or credit journal found."))
        return journal

    def action_open_reconcile_line(self):
        """Jump directly into the interactive Bank Reconciliation workspace focused on this line."""
        self.ensure_one()
        return self.journal_id.action_open_reconcile(
            st_line_id=self.id,
            status="all" if self.is_reconciled else "unreconciled",
        )

    def action_open_reconciliation_workspace(self):
        """Switch from the statement line list view into the OWL Reconciliation workspace."""
        journal = self._resolve_target_journal()
        st_line_id = self.id if len(self) == 1 else False
        status = ("all" if self.is_reconciled else "unreconciled") if len(self) == 1 else False
        statement_id = self.env.context.get("default_statement_id") or False
        return journal.action_open_reconcile(
            st_line_id=st_line_id,
            statement_id=statement_id,
            status=status,
        )

    def action_import_bank_statement(self):
        """Launch the bank statement upload/import wizard for the active journal."""
        journal = self._resolve_target_journal()
        if hasattr(journal, "action_import_bank_statement"):
            return journal.action_import_bank_statement()
        raise UserError(_("Install the ANSIS Bank Statement Import module to upload bank statements."))
