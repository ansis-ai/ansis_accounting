# -*- coding: utf-8 -*-
import json

from odoo import http
from odoo.http import content_disposition, request


class IrasAuditFileController(http.Controller):
    @http.route("/ansis_l10n_sg_reports/iaf/xml", type="http", auth="user")
    def download_iaf_xml(self, report_id, options="{}", **kwargs):
        report = request.env["account.report"].browse(int(report_id))
        if not report.exists():
            return request.not_found()

        try:
            prev_opts = json.loads(options) if options else {}
        except ValueError:
            prev_opts = {}

        resolved_opts = report.get_options(prev_opts)
        xml_bytes = request.env["l10n_sg.iras.audit.file.handler"].generate_iaf_xml(
            resolved_opts,
            validate_xsd=True,
        )
        filename = f"IRAS_IAF_{resolved_opts['date'].get('date_from', '')}_{resolved_opts['date'].get('date_to', '')}.xml"
        return request.make_response(
            xml_bytes,
            headers=[
                ("Content-Type", "application/xml"),
                ("Content-Disposition", content_disposition(filename)),
            ],
        )
