# -*- coding: utf-8 -*-
from odoo import _, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    def action_open_reconcile(self, st_line_id=False, statement_id=False, status=False):
        """Open the interactive OWL split-pane bank reconciliation workspace."""
        self.ensure_one()
        params = {"journal_id": self.id}
        context = {
            "active_id": self.id,
            "default_journal_id": self.id,
        }
        if st_line_id:
            params["st_line_id"] = st_line_id
            context["default_st_line_id"] = st_line_id
        if statement_id:
            params["statement_id"] = statement_id
            context["default_statement_id"] = statement_id
        if status:
            params["status"] = status
        return {
            "type": "ir.actions.client",
            "name": _("Reconcile: %s", self.name),
            "tag": "ansis_bank_reconciliation",
            "params": params,
            "context": context,
        }

    def action_open_bank_transactions(self, statement_id=False):
        """Open Enterprise-style bank statement line list view for this journal/statement."""
        self.ensure_one()
        list_view = self.env.ref("ansis_account_accountant.view_bank_statement_line_list_ansis")
        form_view = self.env.ref("ansis_account_accountant.view_bank_statement_line_form_ansis")
        search_view = self.env.ref("ansis_account_accountant.view_bank_statement_line_search_ansis")

        domain = [("journal_id", "=", self.id)]
        ctx = {"default_journal_id": self.id}
        name = _("Transactions: %s", self.name)
        if statement_id:
            stmt = self.env["account.bank.statement"].browse(int(statement_id)).exists()
            domain.append(("statement_id", "=", int(statement_id)))
            ctx["default_statement_id"] = int(statement_id)
            if stmt and stmt.name:
                name = stmt.name

        return {
            "type": "ir.actions.act_window",
            "name": name,
            "res_model": "account.bank.statement.line",
            "view_mode": "list,form",
            "views": [(list_view.id, "list"), (form_view.id, "form")],
            "search_view_id": [search_view.id, "search"],
            "domain": domain,
            "context": ctx,
        }

    def open_action(self):
        """Route bank/cash/credit journal Transactions button to the statement line list view."""
        self.ensure_one()
        if not self._context.get("action_name") and self.type in ("bank", "cash", "credit"):
            return self.action_open_bank_transactions()
        return super().open_action()
