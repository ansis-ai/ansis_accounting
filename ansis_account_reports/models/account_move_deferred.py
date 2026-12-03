# -*- coding: utf-8 -*-
import calendar
from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


def _split_deferred_slices(start_date, end_date):
    """Yield monthly slice dicts between start_date and end_date inclusive."""
    cur = start_date.replace(day=1)
    while cur <= end_date:
        last_day = calendar.monthrange(cur.year, cur.month)[1]
        month_end = cur.replace(day=last_day)
        s_start = max(start_date, cur)
        s_end = min(end_date, month_end)
        if s_start <= s_end:
            yield {
                "start": s_start,
                "end": s_end,
                "days": (s_end - s_start).days + 1,
                "month_days": last_day,
            }
        cur = cur + relativedelta(months=1)


def compute_deferred_schedule(start_date, end_date, total_amount, method="month", currency=None):
    """Return list of {'start', 'end', 'amount'} slices summing exactly to total_amount."""
    if not start_date or not end_date or end_date < start_date:
        return []
    slices = list(_split_deferred_slices(start_date, end_date))
    if not slices:
        return []

    round_fn = currency.round if currency else (lambda v: round(v, 2))
    if method == "day":
        weights = [float(s["days"]) for s in slices]
    else:
        # Month-based: exact 1.0 weight per full calendar month, prorated only on partial boundary months
        weights = [float(s["days"]) / float(s["month_days"]) for s in slices]

    total_weight = sum(weights) or 1.0
    schedule = []
    allocated = 0.0
    for idx, sl in enumerate(slices):
        if idx == len(slices) - 1:
            amt = round_fn(total_amount - allocated)
        else:
            amt = round_fn(total_amount * (weights[idx] / total_weight))
            allocated += amt
        schedule.append(
            {
                "start": sl["start"],
                "end": sl["end"],
                "amount": amt,
            }
        )
    return schedule


class ResCompany(models.Model):
    _inherit = "res.company"

    deferred_journal_id = fields.Many2one(
        "account.journal",
        string="Deferred Entries Journal",
        domain="[('type', '=', 'general'), ('company_id', '=', id)]",
    )
    deferred_expense_account_id = fields.Many2one(
        "account.account",
        string="Deferred Expense Account",
        domain="[('account_type', '=', 'asset_prepayments')]",
    )
    deferred_revenue_account_id = fields.Many2one(
        "account.account",
        string="Deferred Revenue Account",
        domain="[('account_type', '=', 'liability_current')]",
    )
    generate_deferred_expense_entries_method = fields.Selection(
        [
            ("on_validation", "On bill validation"),
            ("manual", "Manually & Grouped"),
        ],
        string="Generate Deferred Expense Entries",
        default="on_validation",
        required=True,
    )
    generate_deferred_revenue_entries_method = fields.Selection(
        [
            ("on_validation", "On invoice validation"),
            ("manual", "Manually & Grouped"),
        ],
        string="Generate Deferred Revenue Entries",
        default="on_validation",
        required=True,
    )
    deferred_amount_computation = fields.Selection(
        [
            ("month", "Based on months"),
            ("day", "Based on days"),
        ],
        string="Deferred Amount Computation",
        default="month",
        required=True,
    )


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    deferred_journal_id = fields.Many2one(
        related="company_id.deferred_journal_id",
        readonly=False,
    )
    deferred_expense_account_id = fields.Many2one(
        related="company_id.deferred_expense_account_id",
        readonly=False,
    )
    deferred_revenue_account_id = fields.Many2one(
        related="company_id.deferred_revenue_account_id",
        readonly=False,
    )
    generate_deferred_expense_entries_method = fields.Selection(
        related="company_id.generate_deferred_expense_entries_method",
        readonly=False,
    )
    generate_deferred_revenue_entries_method = fields.Selection(
        related="company_id.generate_deferred_revenue_entries_method",
        readonly=False,
    )
    deferred_amount_computation = fields.Selection(
        related="company_id.deferred_amount_computation",
        readonly=False,
    )


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    deferred_start_date = fields.Date(string="Start Date", copy=True)
    deferred_end_date = fields.Date(string="End Date", copy=True)
    has_abnormal_deferred_dates = fields.Boolean(
        string="Abnormal Deferred Dates",
        compute="_compute_has_abnormal_deferred_dates",
    )

    @api.depends("deferred_start_date", "deferred_end_date")
    def _compute_has_abnormal_deferred_dates(self):
        for line in self:
            line.has_abnormal_deferred_dates = bool(
                line.deferred_start_date
                and line.deferred_end_date
                and line.deferred_end_date < line.deferred_start_date
            )


class AccountMove(models.Model):
    _inherit = "account.move"

    deferred_move_ids = fields.Many2many(
        "account.move",
        "account_move_deferred_rel",
        "original_move_id",
        "deferred_move_id",
        string="Deferred Entries",
        copy=False,
    )
    deferred_original_move_ids = fields.Many2many(
        "account.move",
        "account_move_deferred_rel",
        "deferred_move_id",
        "original_move_id",
        string="Original Invoices/Bills",
        copy=False,
    )
    deferred_entry_count = fields.Integer(
        string="Deferred Entries Count",
        compute="_compute_deferred_entry_count",
    )

    @api.depends("deferred_move_ids")
    def _compute_deferred_entry_count(self):
        for move in self:
            move.deferred_entry_count = len(move.deferred_move_ids)

    def action_open_deferred_moves(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Deferred Entries"),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("id", "in", self.deferred_move_ids.ids)],
        }

    def _post(self, soft=True):
        posted = super()._post(soft=soft)
        if not self.env.context.get("ansis_skip_deferral_gen"):
            for move in posted:
                if move.move_type in ("out_invoice", "out_refund"):
                    if move.company_id.generate_deferred_revenue_entries_method == "on_validation":
                        move._generate_deferred_entries()
                elif move.move_type in ("in_invoice", "in_refund"):
                    if move.company_id.generate_deferred_expense_entries_method == "on_validation":
                        move._generate_deferred_entries()
        return posted

    def _get_deferral_lines_and_accounts(self):
        self.ensure_one()
        comp = self.company_id
        def_lines = self.invoice_line_ids.filtered(
            lambda l: (
                l.display_type not in ("line_section", "line_note")
                and l.deferred_start_date
                and l.deferred_end_date
                and not comp.currency_id.is_zero(l.balance)
            )
        )
        for line in def_lines:
            if line.deferred_end_date < line.deferred_start_date:
                raise UserError(
                    _("Deferred End Date cannot precede Deferred Start Date on line '%s'.", line.name)
                )
        is_rev = self.move_type in ("out_invoice", "out_refund")
        bs_account = comp.deferred_revenue_account_id if is_rev else comp.deferred_expense_account_id
        return def_lines, bs_account, is_rev

    def _generate_deferred_entries(self):
        created_all = self.env["account.move"]
        for move in self:
            if move.state != "posted":
                continue
            if move.deferred_move_ids.filtered(lambda m: m.state == "posted"):
                continue

            comp = move.company_id
            def_lines, bs_account, _is_rev = move._get_deferral_lines_and_accounts()
            if not def_lines:
                continue

            journal = comp.deferred_journal_id
            if not journal:
                raise UserError(
                    _("Please configure a Deferred Entries Journal in Accounting Settings for %s.", comp.name)
                )
            if not bs_account:
                kind = _("Deferred Revenue") if _is_rev else _("Deferred Expense")
                raise UserError(
                    _("Please configure a %s Account in Accounting Settings for %s.", kind, comp.name)
                )

            Move = self.env["account.move"].with_company(comp).with_context(ansis_skip_deferral_gen=True)
            move_date = move.date or fields.Date.context_today(move)
            comp_curr = comp.currency_id
            method = comp.deferred_amount_computation or "month"

            # 1) Reclassification entry on move.date
            reclass_lines = []
            slice_buckets = {}  # date_end -> list of (pl_account, label, signed_amount)
            for aml in def_lines:
                # Clear original P&L line balance into bs_account
                if aml.balance > 0:
                    # Expense-side: Credit P&L, Debit BS
                    reclass_lines.append((0, 0, {
                        "name": _("Deferral reclassification: %s", aml.name or move.name),
                        "account_id": aml.account_id.id,
                        "partner_id": move.partner_id.id,
                        "debit": 0.0,
                        "credit": comp_curr.round(aml.balance),
                    }))
                    reclass_lines.append((0, 0, {
                        "name": _("Deferral reclassification: %s", aml.name or move.name),
                        "account_id": bs_account.id,
                        "partner_id": move.partner_id.id,
                        "debit": comp_curr.round(aml.balance),
                        "credit": 0.0,
                    }))
                else:
                    # Revenue-side: Debit P&L, Credit BS
                    amt = comp_curr.round(-aml.balance)
                    reclass_lines.append((0, 0, {
                        "name": _("Deferral reclassification: %s", aml.name or move.name),
                        "account_id": aml.account_id.id,
                        "partner_id": move.partner_id.id,
                        "debit": amt,
                        "credit": 0.0,
                    }))
                    reclass_lines.append((0, 0, {
                        "name": _("Deferral reclassification: %s", aml.name or move.name),
                        "account_id": bs_account.id,
                        "partner_id": move.partner_id.id,
                        "debit": 0.0,
                        "credit": amt,
                    }))

                sched = compute_deferred_schedule(
                    aml.deferred_start_date,
                    aml.deferred_end_date,
                    aml.balance,
                    method=method,
                    currency=comp_curr,
                )
                for sl in sched:
                    if comp_curr.is_zero(sl["amount"]):
                        continue
                    slice_buckets.setdefault(sl["end"], []).append(
                        (aml.account_id, aml.name or move.name, sl["amount"])
                    )

            move_created = self.env["account.move"]
            if reclass_lines:
                reclass_move = Move.create(
                    {
                        "move_type": "entry",
                        "date": move_date,
                        "journal_id": journal.id,
                        "ref": _("Deferral of %s", move.name),
                        "line_ids": reclass_lines,
                    }
                )
                reclass_move.action_post()
                move_created |= reclass_move

            for rec_date in sorted(slice_buckets.keys()):
                rec_lines = []
                for pl_acct, lbl, signed_amt in slice_buckets[rec_date]:
                    if signed_amt > 0:
                        # Recognize Expense: Debit P&L, Credit BS
                        amt = comp_curr.round(signed_amt)
                        rec_lines.append((0, 0, {
                            "name": _("Deferral recognition (%s): %s", rec_date, lbl),
                            "account_id": pl_acct.id,
                            "partner_id": move.partner_id.id,
                            "debit": amt,
                            "credit": 0.0,
                        }))
                        rec_lines.append((0, 0, {
                            "name": _("Deferral recognition (%s): %s", rec_date, lbl),
                            "account_id": bs_account.id,
                            "partner_id": move.partner_id.id,
                            "debit": 0.0,
                            "credit": amt,
                        }))
                    else:
                        # Recognize Revenue: Debit BS, Credit P&L
                        amt = comp_curr.round(-signed_amt)
                        rec_lines.append((0, 0, {
                            "name": _("Deferral recognition (%s): %s", rec_date, lbl),
                            "account_id": bs_account.id,
                            "partner_id": move.partner_id.id,
                            "debit": amt,
                            "credit": 0.0,
                        }))
                        rec_lines.append((0, 0, {
                            "name": _("Deferral recognition (%s): %s", rec_date, lbl),
                            "account_id": pl_acct.id,
                            "partner_id": move.partner_id.id,
                            "debit": 0.0,
                            "credit": amt,
                        }))
                if rec_lines:
                    rec_move = Move.create(
                        {
                            "move_type": "entry",
                            "date": rec_date,
                            "journal_id": journal.id,
                            "ref": _("Recognition (%s) of %s", rec_date, move.name),
                            "line_ids": rec_lines,
                        }
                    )
                    rec_move.action_post()
                    move_created |= rec_move

            if move_created:
                move.deferred_move_ids = [(4, m.id) for m in move_created]
                created_all |= move_created
        return created_all


class AnsisDeferredReportHandler(models.AbstractModel):
    """Deferred Revenue & Deferred Expense Report Handler."""

    _name = "ansis.deferred.report.handler"
    _inherit = "ansis.account.report.custom.handler"
    _description = "Deferred Revenue / Expense Report Handler"

    def _is_expense_report(self, report, options):
        if options.get("deferred_type"):
            return options["deferred_type"] == "expense"
        return "expense" in (report.name or "").lower()

    def _get_custom_buttons(self, report, options):
        return [
            {
                "key": "generate_entries",
                "name": _("Generate Entries"),
                "primary": True,
            }
        ]

    def _get_candidate_lines(self, report, options):
        is_expense = self._is_expense_report(report, options)
        move_types = ("in_invoice", "in_refund") if is_expense else ("out_invoice", "out_refund")
        states = ("posted", "draft") if options.get("all_entries") else ("posted",)
        dom = [
            ("company_id", "in", options["company_ids"]),
            ("parent_state", "in", states),
            ("move_id.move_type", "in", move_types),
            ("display_type", "not in", ("line_section", "line_note")),
            ("deferred_start_date", "!=", False),
            ("deferred_end_date", "!=", False),
        ]
        if options.get("selected_journal_ids"):
            dom.append(("journal_id", "in", options["selected_journal_ids"]))
        if options.get("selected_partner_ids"):
            dom.append(("partner_id", "in", options["selected_partner_ids"]))
        return self.env["account.move.line"].search(dom, order="account_id asc, deferred_start_date asc, id asc"), is_expense

    def _dynamic_lines_generator(self, report, options):
        period = options["column_groups"][0]
        d_from = (
            fields.Date.to_date(period["date_from"])
            if period.get("date_from")
            else fields.Date.context_today(self).replace(day=1)
        )
        d_to = (
            fields.Date.to_date(period["date_to"])
            if period.get("date_to")
            else fields.Date.context_today(self)
        )
        unfold_all = bool(options.get("unfold_all"))
        unfolded_set = set(options.get("unfolded_lines") or [])
        search_q = (options.get("search") or "").lower()

        amls, is_expense = self._get_candidate_lines(report, options)
        sign = 1.0 if is_expense else -1.0

        by_account = {}
        acct_objs = {}
        for aml in amls:
            if aml.deferred_end_date < aml.deferred_start_date:
                continue
            # Only include lines overlapping up to d_to or still active
            if aml.deferred_start_date > d_to:
                continue
            acct = aml.account_id
            comp = aml.company_id
            display_total = comp.currency_id.round(sign * aml.balance)
            if comp.currency_id.is_zero(display_total):
                continue

            if search_q and search_q not in (acct.name or "").lower() and search_q not in (aml.move_id.name or "").lower() and search_q not in (aml.name or "").lower():
                continue

            sched = compute_deferred_schedule(
                aml.deferred_start_date,
                aml.deferred_end_date,
                display_total,
                method=comp.deferred_amount_computation or "month",
                currency=comp.currency_id,
            )
            before_val = comp.currency_id.round(sum(s["amount"] for s in sched if s["end"] < d_from))
            current_val = comp.currency_id.round(
                sum(s["amount"] for s in sched if d_from <= s["end"] <= d_to)
            )
            later_val = comp.currency_id.round(display_total - before_val - current_val)

            acct_objs[acct.id] = acct
            adata = by_account.setdefault(
                acct.id,
                {"total": 0.0, "before": 0.0, "current": 0.0, "later": 0.0, "items": []},
            )
            adata["total"] += display_total
            adata["before"] += before_val
            adata["current"] += current_val
            adata["later"] += later_val
            adata["items"].append(
                {
                    "aml": aml,
                    "total": display_total,
                    "before": before_val,
                    "current": current_val,
                    "later": later_val,
                }
            )

        lines = []
        grand = {"total": 0.0, "before": 0.0, "current": 0.0, "later": 0.0}

        for aid in sorted(by_account.keys(), key=lambda i: acct_objs[i].code or ""):
            acct = acct_objs[aid]
            adata = by_account[aid]
            for k in grand:
                grand[k] += adata[k]

            a_key = f"def_acct:{aid}"
            is_unfolded = unfold_all or (a_key in unfolded_set)

            cols = [
                self._make_col(report, adata.get(c["expression_label"], 0.0), c)
                for c in options["columns"]
            ]
            lines.append(
                self._make_line(
                    a_key,
                    f"{acct.code or ''} {acct.name}".strip(),
                    cols,
                    level=0,
                    unfoldable=True,
                    unfolded=is_unfolded,
                )
            )

            if is_unfolded:
                for item in adata["items"]:
                    aml = item["aml"]
                    sub_cols = [
                        self._make_col(report, item.get(c["expression_label"], 0.0), c)
                        for c in options["columns"]
                    ]
                    lines.append(
                        self._make_line(
                            f"def_aml:{aml.id}",
                            f"{aml.move_id.name} ({aml.deferred_start_date} -> {aml.deferred_end_date})",
                            sub_cols,
                            level=1,
                            parent_id=a_key,
                        )
                    )

        tot_cols = [
            self._make_col(report, grand.get(c["expression_label"], 0.0), c)
            for c in options["columns"]
        ]
        lines.append(self._make_line("def_total", _("Total"), tot_cols, level=0))
        return lines

    def _button_generate_entries(self, report, options):
        amls, _is_expense = self._get_candidate_lines(report, options)
        moves = amls.mapped("move_id").filtered(
            lambda m: m.state == "posted" and not m.deferred_move_ids.filtered(lambda dm: dm.state == "posted")
        )
        if not moves:
            raise UserError(_("All posted deferred lines already have deferral entries generated."))
        created = moves._generate_deferred_entries()
        return {
            "type": "ir.actions.act_window",
            "name": _("Generated Deferred Entries"),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("id", "in", created.ids)],
        }
