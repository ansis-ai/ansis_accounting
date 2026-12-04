/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class BankReconciliationWorkspace extends Component {
    static template = "ansis_account_accountant.BankReconciliationWorkspace";
    static props = {
        action: { type: Object, optional: true },
        actionId: { type: Number, optional: true },
        className: { type: String, optional: true },
        updateActionState: { type: Function, optional: true },
    };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        const params = this.props.action?.params || {};
        const ctx = this.props.action?.context || {};
        this.journalId = params.journal_id || ctx.default_journal_id || ctx.active_id || false;
        this.initialLineId = params.st_line_id || ctx.default_st_line_id || null;
        this.statementId = params.statement_id || ctx.default_statement_id || false;

        this.state = useState({
            loading: true,
            busy: false,
            journal: {},
            lines: [],
            totalCount: 0,
            reconcileModels: [],
            accounts: [],
            taxes: [],
            filters: {
                status: params.status || "unreconciled",
                search: "",
                statement_id: this.statementId || false,
            },
            selectedLineId: null,
            lineDetail: null,
            counterpartLines: [],
            activeTab: "match",
            matchQuery: "",
            matchFilterMode: "all",
            matchCandidates: [],
            matchLimit: 20,
            matchOffset: 0,
            matchTotalCount: 0,
            checkedIds: new Set(),
            bulkModelId: "",
            manualForm: {
                accountId: "",
                label: "",
                amount: 0,
                taxId: "",
            },
            noteText: "",
            showDocPreview: false,
            selectedAttachmentId: null,
            showNewModal: false,
            newLineForm: {
                date: new Date().toISOString().slice(0, 10),
                payment_ref: "",
                amount: 0,
                ref: "",
            },
        });

        onWillStart(async () => {
            await this.loadWorkspace(this.initialLineId);
        });
    }

    formatMoney(amount) {
        const dec = this.state.journal.decimal_places ?? 2;
        const val = Number(amount || 0).toLocaleString(undefined, {
            minimumFractionDigits: dec,
            maximumFractionDigits: dec,
        });
        const sym = this.state.journal.currency_symbol || "$";
        return this.state.journal.currency_position === "after"
            ? `${val} ${sym}`
            : `${sym} ${val}`;
    }

    get groupedLines() {
        const groups = [];
        const byKey = new Map();
        for (const line of this.state.lines) {
            const key = line.statement_id || 0;
            if (!byKey.has(key)) {
                const grp = {
                    key,
                    name: line.statement_name || "Unassigned Statement",
                    lines: [],
                };
                byKey.set(key, grp);
                groups.push(grp);
            }
            byKey.get(key).lines.push(line);
        }
        return groups;
    }

    get targetCounterpartBalance() {
        return Number(this.state.lineDetail?.target_counterpart_balance || 0);
    }

    get activeAttachment() {
        const atts = this.state.lineDetail?.attachments || [];
        if (!atts.length) return null;
        return atts.find((a) => a.id === this.state.selectedAttachmentId) || atts[0];
    }

    toggleDocPreview() {
        this.state.showDocPreview = !this.state.showDocPreview;
    }

    onAttachmentSelect(ev) {
        this.state.selectedAttachmentId = parseInt(ev.target.value, 10) || null;
    }

    get currentCounterpartBalance() {
        return this.state.counterpartLines.reduce(
            (sum, item) => sum + Number(item.balance || 0),
            0
        );
    }

    get remainingBalance() {
        return Math.round((this.targetCounterpartBalance - this.currentCounterpartBalance) * 100) / 100;
    }

    get isBalanced() {
        return (
            this.state.counterpartLines.length > 0 &&
            Math.abs(this.remainingBalance) < 0.005
        );
    }

    get checkedCount() {
        return this.state.checkedIds.size;
    }

    get matchPageStart() {
        return this.state.matchTotalCount ? this.state.matchOffset + 1 : 0;
    }

    get matchPageEnd() {
        return Math.min(
            this.state.matchOffset + this.state.matchCandidates.length,
            this.state.matchTotalCount
        );
    }

    get matchPageNumber() {
        return Math.floor(this.state.matchOffset / this.state.matchLimit) + 1;
    }

    get matchTotalPages() {
        return Math.max(1, Math.ceil(this.state.matchTotalCount / this.state.matchLimit));
    }

    async loadWorkspace(preferredLineId = null) {
        if (!this.journalId) {
            const journals = await this.orm.searchRead(
                "account.journal",
                [["type", "in", ["bank", "cash", "credit"]]],
                ["id"],
                { limit: 1 }
            );
            if (journals.length) {
                this.journalId = journals[0].id;
            }
        }
        if (!this.journalId) {
            this.state.loading = false;
            return;
        }

        this.state.loading = true;
        try {
            const filters = {
                ...this.state.filters,
                focus_line_id: preferredLineId || false,
            };
            const data = await this.orm.call(
                "ansis.bank.rec.service",
                "get_workspace_data",
                [this.journalId, filters]
            );
            this.state.journal = data.journal;
            this.state.lines = data.lines;
            this.state.totalCount = data.total_count;
            this.state.reconcileModels = data.reconcile_models;
            this.state.accounts = data.accounts;
            this.state.taxes = data.taxes;
            if (!this.state.bulkModelId && data.reconcile_models.length) {
                this.state.bulkModelId = String(data.reconcile_models[0].id);
            }
            if (!this.state.manualForm.accountId && data.accounts.length) {
                this.state.manualForm.accountId = String(data.accounts[0].id);
            }

            const validIds = new Set(data.lines.map((l) => l.id));
            for (const id of [...this.state.checkedIds]) {
                if (!validIds.has(id)) {
                    this.state.checkedIds.delete(id);
                }
            }

            const targetId =
                preferredLineId && validIds.has(preferredLineId)
                    ? preferredLineId
                    : data.lines[0]?.id || null;

            if (targetId) {
                await this.selectLine(targetId);
            } else {
                this.state.selectedLineId = null;
                this.state.lineDetail = null;
                this.state.counterpartLines = [];
                this.state.matchCandidates = [];
                this.state.matchTotalCount = 0;
                this.state.matchOffset = 0;
            }
        } finally {
            this.state.loading = false;
        }
    }

    async selectLine(lineId) {
        this.state.selectedLineId = lineId;
        this.state.matchOffset = 0;
        const detail = await this.orm.call(
            "ansis.bank.rec.service",
            "get_line_detail",
            [lineId]
        );
        this.state.lineDetail = detail;
        this.state.matchCandidates = detail.match_candidates || [];
        this.state.matchLimit = detail.match_candidates_limit || 20;
        this.state.matchTotalCount =
            detail.match_candidates_total ?? this.state.matchCandidates.length;
        if (detail.line.is_reconciled) {
            this.state.counterpartLines = (detail.counterpart_lines || []).map((l) => ({ ...l }));
        } else if (detail.line.suggestion?.lines?.length) {
            this.state.counterpartLines = detail.line.suggestion.lines.map((l) => ({ ...l }));
        } else {
            this.state.counterpartLines = [];
        }
        this.prefillManualAmount();
    }

    prefillManualAmount() {
        const rem = this.remainingBalance;
        this.state.manualForm.amount = rem;
        this.state.manualForm.label = this.state.lineDetail?.line?.payment_ref || "";
    }

    async setStatusFilter(status) {
        this.state.filters.status = status;
        await this.loadWorkspace();
    }

    async onSearchInput(ev) {
        this.state.filters.search = ev.target.value;
        await this.loadWorkspace();
    }

    async clearStatementFilter() {
        this.state.filters.statement_id = false;
        this.statementId = false;
        await this.loadWorkspace();
    }

    async openListView() {
        if (!this.journalId) return;
        const actionDesc = await this.orm.call(
            "account.journal",
            "action_open_bank_transactions",
            [[this.journalId]],
            { statement_id: this.state.filters.statement_id || false }
        );
        if (actionDesc) {
            await this.action.doAction(actionDesc);
        }
    }

    async refreshMatchCandidates() {
        if (!this.state.selectedLineId) return;
        const page = await this.orm.call(
            "ansis.bank.rec.service",
            "search_match_entries_paginated",
            [
                this.state.selectedLineId,
                this.state.matchQuery,
                this.state.matchFilterMode,
                this.state.matchLimit,
                this.state.matchOffset,
            ]
        );
        this.state.matchCandidates = page.items || [];
        this.state.matchTotalCount = page.total_count || 0;
    }

    async onMatchSearchChange(ev) {
        this.state.matchQuery = ev.target.value;
        this.state.matchOffset = 0;
        await this.refreshMatchCandidates();
    }

    async setMatchFilterMode(mode) {
        this.state.matchFilterMode = mode;
        this.state.matchOffset = 0;
        await this.refreshMatchCandidates();
    }

    async prevMatchPage() {
        if (this.state.matchOffset <= 0) return;
        this.state.matchOffset = Math.max(0, this.state.matchOffset - this.state.matchLimit);
        await this.refreshMatchCandidates();
    }

    async nextMatchPage() {
        if (this.state.matchOffset + this.state.matchLimit >= this.state.matchTotalCount) return;
        this.state.matchOffset += this.state.matchLimit;
        await this.refreshMatchCandidates();
    }

    addMatchCandidate(cand) {
        if (this.state.lineDetail?.line?.is_reconciled) return;
        if (this.state.counterpartLines.some((l) => l.aml_id === cand.aml_id)) return;
        let bal = Number(cand.suggested_counterpart_balance || 0);
        // Cap partial matching if residual exceeds remaining needed balance of same sign
        const rem = this.remainingBalance;
        if (rem !== 0 && Math.sign(bal) === Math.sign(rem) && Math.abs(bal) > Math.abs(rem)) {
            bal = rem;
        }
        this.state.counterpartLines.push({
            kind: "match",
            aml_id: cand.aml_id,
            account_id: cand.account_id,
            account_name: cand.account_name,
            partner_id: cand.partner_id,
            partner_name: cand.partner_name,
            name: `${cand.move_name}: ${cand.name}`.trim(),
            balance: bal,
            tax_ids: [],
            tax_names: [],
        });
        this.prefillManualAmount();
    }

    addManualLine() {
        if (this.state.lineDetail?.line?.is_reconciled) return;
        const accountId = parseInt(this.state.manualForm.accountId, 10);
        if (!accountId) {
            this.notification.add("Please choose an account.", { type: "warning" });
            return;
        }
        const acc = this.state.accounts.find((a) => a.id === accountId);
        const taxId = this.state.manualForm.taxId ? parseInt(this.state.manualForm.taxId, 10) : false;
        const tax = taxId ? this.state.taxes.find((t) => t.id === taxId) : null;
        const bal = Number(this.state.manualForm.amount || 0);
        if (!bal) {
            this.notification.add("Amount cannot be zero.", { type: "warning" });
            return;
        }
        this.state.counterpartLines.push({
            kind: "manual",
            aml_id: false,
            account_id: accountId,
            account_name: acc ? acc.display_name : "",
            partner_id: this.state.lineDetail?.line?.partner_id || false,
            partner_name: this.state.lineDetail?.line?.partner_name || "",
            name: this.state.manualForm.label || acc?.name || "Manual Entry",
            balance: bal,
            tax_ids: taxId ? [taxId] : [],
            tax_names: tax ? [tax.name] : [],
        });
        this.prefillManualAmount();
    }

    removeCounterpartLine(idx) {
        if (this.state.lineDetail?.line?.is_reconciled) return;
        this.state.counterpartLines.splice(idx, 1);
        this.prefillManualAmount();
    }

    async applyModel(modelId) {
        if (!this.state.selectedLineId) return;
        const res = await this.orm.call(
            "ansis.bank.rec.service",
            "apply_reconcile_model",
            [this.state.selectedLineId, modelId]
        );
        if (!res.matched || !res.lines?.length) {
            this.notification.add("This model did not match the selected statement line.", {
                type: "info",
            });
            return;
        }
        this.state.counterpartLines = res.lines.map((l) => ({ ...l }));
        this.prefillManualAmount();
    }

    applySuggestion() {
        const suggestion = this.state.lineDetail?.line?.suggestion;
        if (!suggestion?.lines?.length) return;
        this.state.counterpartLines = suggestion.lines.map((l) => ({ ...l }));
        this.prefillManualAmount();
    }

    async validateSelected() {
        if (!this.state.selectedLineId || !this.isBalanced) return;
        this.state.busy = true;
        try {
            const currentIdx = this.state.lines.findIndex(
                (l) => l.id === this.state.selectedLineId
            );
            const nextLine = this.state.lines[currentIdx + 1] || this.state.lines[currentIdx - 1];
            await this.orm.call(
                "ansis.bank.rec.service",
                "validate_reconciliation",
                [
                    this.state.selectedLineId,
                    this.state.counterpartLines,
                    this.state.lineDetail?.line?.partner_id || false,
                    !this.state.lineDetail?.line?.checked,
                ]
            );
            this.notification.add("Transaction validated.", { type: "success" });
            await this.loadWorkspace(nextLine?.id || null);
        } finally {
            this.state.busy = false;
        }
    }

    async resetSelected() {
        if (!this.state.selectedLineId) return;
        this.state.busy = true;
        try {
            await this.orm.call(
                "ansis.bank.rec.service",
                "reset_reconciliation",
                [this.state.selectedLineId]
            );
            this.notification.add("Reconciliation reset.", { type: "info" });
            await this.loadWorkspace(this.state.selectedLineId);
        } finally {
            this.state.busy = false;
        }
    }

    async toggleToCheck() {
        if (!this.state.selectedLineId) return;
        const res = await this.orm.call(
            "ansis.bank.rec.service",
            "toggle_to_check",
            [this.state.selectedLineId]
        );
        if (this.state.lineDetail?.line) {
            this.state.lineDetail.line.checked = res.checked;
        }
        const row = this.state.lines.find((l) => l.id === this.state.selectedLineId);
        if (row) row.checked = res.checked;
    }

    async postNote() {
        if (!this.state.selectedLineId || !this.state.noteText.trim()) return;
        const messages = await this.orm.call(
            "ansis.bank.rec.service",
            "post_chatter_note",
            [this.state.selectedLineId, this.state.noteText]
        );
        this.state.lineDetail.messages = messages;
        this.state.noteText = "";
    }

    toggleLineCheckbox(lineId, ev) {
        ev.stopPropagation();
        if (this.state.checkedIds.has(lineId)) {
            this.state.checkedIds.delete(lineId);
        } else {
            this.state.checkedIds.add(lineId);
        }
    }

    selectAllVisible() {
        for (const line of this.state.lines) {
            if (!line.is_reconciled) {
                this.state.checkedIds.add(line.id);
            }
        }
    }

    clearChecked() {
        this.state.checkedIds.clear();
    }

    async bulkApplyModel() {
        const modelId = parseInt(this.state.bulkModelId, 10);
        const ids = [...this.state.checkedIds];
        if (!modelId || !ids.length) return;
        this.state.busy = true;
        try {
            const res = await this.orm.call(
                "ansis.bank.rec.service",
                "bulk_apply_model_and_validate",
                [ids, modelId]
            );
            this.notification.add(
                `Validated ${res.validated_ids.length} line(s), skipped ${res.skipped_ids.length}.`,
                { type: res.validated_ids.length ? "success" : "warning" }
            );
            this.state.checkedIds.clear();
            await this.loadWorkspace();
        } finally {
            this.state.busy = false;
        }
    }

    async bulkAutoValidate() {
        const ids = [...this.state.checkedIds];
        this.state.busy = true;
        try {
            const res = await this.orm.call(
                "ansis.bank.rec.service",
                "bulk_auto_validate_suggestions",
                [this.journalId, ids.length ? ids : null, false]
            );
            this.notification.add(
                `Auto-validated ${res.validated_ids.length} line(s), skipped ${res.skipped_ids.length}.`,
                { type: res.validated_ids.length ? "success" : "info" }
            );
            this.state.checkedIds.clear();
            await this.loadWorkspace();
        } finally {
            this.state.busy = false;
        }
    }

    async openImportWizard() {
        const actionDesc = await this.orm.call(
            "account.journal",
            "action_import_bank_statement",
            [[this.journalId]]
        );
        await this.action.doAction(actionDesc, {
            onClose: async () => {
                await this.loadWorkspace();
            },
        });
    }

    async createNewTransaction() {
        this.state.busy = true;
        try {
            const created = await this.orm.call(
                "ansis.bank.rec.service",
                "create_statement_line",
                [this.journalId, this.state.newLineForm]
            );
            this.state.showNewModal = false;
            this.state.newLineForm.payment_ref = "";
            this.state.newLineForm.amount = 0;
            this.state.newLineForm.ref = "";
            await this.loadWorkspace(created.id);
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("actions").add("ansis_bank_reconciliation", BankReconciliationWorkspace);
