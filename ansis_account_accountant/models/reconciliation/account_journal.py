# -*- coding: utf-8 -*-
from odoo import _, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    def action_open_reconcile(self):
        """Open the interactive OWL split-pane bank reconciliation workspace."""
        self.ensure_one()
        return {
            "type": "ir.actions.client",
            "name": _("Reconcile: %s", self.name),
            "tag": "ansis_bank_reconciliation",
            "params": {"journal_id": self.id},
            "context": {
                "active_id": self.id,
                "default_journal_id": self.id,
            },
        }
