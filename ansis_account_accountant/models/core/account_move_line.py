# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    def action_reconcile(self):
        """Open the manual reconciliation wizard for the selected journal items."""
        if not self:
            raise UserError(_("Please select at least one journal item to reconcile."))
        return {
            "name": _("Reconcile"),
            "type": "ir.actions.act_window",
            "res_model": "account.reconcile.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_move_line_ids": self.ids,
                "active_ids": self.ids,
                "active_model": "account.move.line",
            },
        }

    def action_open_auto_reconcile_wizard(self):
        """Open the auto-reconciliation wizard scoped to the selected journal items."""
        return {
            "name": _("Auto-Reconcile"),
            "type": "ir.actions.act_window",
            "res_model": "account.auto.reconcile.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_line_ids": self.ids,
                "active_ids": self.ids,
                "active_model": "account.move.line",
            },
        }
