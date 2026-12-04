# -*- coding: utf-8 -*-
from odoo import api, models

from ..hooks import sync_accounting_menu_translations


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    @api.model
    def _ansis_sync_accounting_menu_name(self):
        """Ensure account.menu_finance displays 'Accounting' across all active locales."""
        sync_accounting_menu_translations(self.env, uninstall=False)
