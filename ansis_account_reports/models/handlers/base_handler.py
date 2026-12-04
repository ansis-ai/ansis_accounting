# -*- coding: utf-8 -*-
from odoo import models


class AnsisAccountReportCustomHandler(models.AbstractModel):
    _name = "ansis.account.report.custom.handler"
    _description = "Base Custom Report Handler"

    def _make_col(
        self,
        report,
        value,
        col_meta,
        auditable=False,
        blank_if_zero=None,
    ):
        fig_type = col_meta.get("figure_type", "monetary")
        if blank_if_zero is None:
            blank_if_zero = col_meta.get("blank_if_zero", False)
        return {
            "no_format": value,
            "name": report._format_figure(value, fig_type, blank_if_zero),
            "figure_type": fig_type,
            "auditable": auditable,
            "expression_label": col_meta.get("expression_label"),
            "column_group_key": col_meta.get("column_group_key"),
        }

    def _make_str_col(self, value, col_meta):
        return {
            "no_format": value,
            "name": value or "",
            "figure_type": "string",
            "auditable": False,
            "expression_label": col_meta.get("expression_label"),
            "column_group_key": col_meta.get("column_group_key"),
        }

    def _make_line(
        self,
        line_id,
        name,
        columns,
        level=0,
        unfoldable=False,
        unfolded=False,
        parent_id=None,
        account_id=False,
    ):
        return {
            "id": line_id,
            "name": name,
            "code": "",
            "level": level,
            "unfoldable": unfoldable,
            "unfolded": unfolded,
            "parent_id": parent_id,
            "account_id": account_id,
            "columns": columns,
        }
