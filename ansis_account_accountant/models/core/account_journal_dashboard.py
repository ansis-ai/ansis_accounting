# -*- coding: utf-8 -*-
from odoo import _, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    def action_open_reconcile(self):
        """Open unreconciled statement lines for this bank/cash/credit journal.

        Milestone 3 upgrades this action to open the interactive OWL split-pane
        bank reconciliation workspace.
        """
        self.ensure_one()
        return {
            "name": _("Reconcile: %s", self.name),
            "type": "ir.actions.act_window",
            "res_model": "account.bank.statement.line",
            "view_mode": "list,form",
            "domain": [
                ("journal_id", "=", self.id),
                ("is_reconciled", "=", False),
            ],
            "context": {
                "default_journal_id": self.id,
                "search_default_journal_id": self.id,
            },
        }
