# -*- coding: utf-8 -*-
import json

from odoo import http
from odoo.http import content_disposition, request


class AnsisAccountReportController(http.Controller):

    @http.route(
        ["/ansis_account_reports/report/xlsx", "/ansis_accountant/report/xlsx"],
        type="http",
        auth="user",
    )
    def export_report_xlsx(self, report_id, options="{}", **kwargs):
        report = request.env["account.report"].browse(int(report_id)).exists()
        if not report:
            return request.not_found()
        parsed_opts = json.loads(options or "{}")
        xlsx_bytes = report.export_to_xlsx(parsed_opts)
        filename = f"{report.name.replace(' ', '_')}.xlsx"
        return request.make_response(
            xlsx_bytes,
            headers=[
                (
                    "Content-Type",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                ),
                ("Content-Disposition", content_disposition(filename)),
            ],
        )

    @http.route(
        ["/ansis_account_reports/report/pdf", "/ansis_accountant/report/pdf"],
        type="http",
        auth="user",
    )
    def export_report_pdf(self, report_id, options="{}", **kwargs):
        report = request.env["account.report"].browse(int(report_id)).exists()
        if not report:
            return request.not_found()
        parsed_opts = json.loads(options or "{}")
        pdf_bytes = report.export_to_pdf(parsed_opts)
        filename = f"{report.name.replace(' ', '_')}.pdf"
        return request.make_response(
            pdf_bytes,
            headers=[
                ("Content-Type", "application/pdf"),
                ("Content-Disposition", content_disposition(filename)),
            ],
        )
