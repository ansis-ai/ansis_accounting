/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class AccountReportViewer extends Component {
    static template = "ansis_account_reports.AccountReportViewer";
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
        this.reportId = params.report_id || ctx.default_report_id || ctx.active_id || false;
        this.initialOptions = params.options || ctx.initial_options || null;

        this.state = useState({
            loading: true,
            reportName: "Accounting Report",
            customHandlerModelName: "",
            options: null,
            columns: [],
            lines: [],
            annotations: {},
            customButtons: [],
            searchText: "",
            annotationModal: {
                open: false,
                lineKey: null,
                lineName: "",
                text: "",
            },
        });

        onWillStart(async () => {
            await this.reloadReport(this.initialOptions);
        });
    }

    get isGeneralLedger() {
        return this.state.customHandlerModelName === "ansis.general.ledger.report.handler";
    }

    async reloadReport(overrideOptions = null) {
        if (!this.reportId) {
            const reps = await this.orm.searchRead("account.report", [], ["id"], { limit: 1 });
            if (reps.length) this.reportId = reps[0].id;
        }
        if (!this.reportId) {
            this.state.loading = false;
            return;
        }
        this.state.loading = true;
        try {
            const prevOpts = overrideOptions || this.state.options || {};
            const data = await this.orm.call(
                "account.report",
                "get_report_information",
                [this.reportId, prevOpts]
            );
            this.reportId = data.report_id;
            this.state.reportName = data.report_name;
            this.state.customHandlerModelName = data.custom_handler_model_name || "";
            this.state.options = data.options;
            this.state.columns = data.columns;
            this.state.lines = data.lines;
            this.state.annotations = data.annotations || {};
            this.state.customButtons = data.custom_buttons || [];
            this.state.searchText = data.options?.search || "";
        } finally {
            this.state.loading = false;
        }
    }

    async onVariantChange(ev) {
        const variantId = parseInt(ev.target.value, 10);
        const nextOpts = { ...this.state.options, selected_variant_id: variantId };
        this.reportId = variantId;
        await this.reloadReport(nextOpts);
    }

    async onDatePresetChange(ev) {
        const preset = ev.target.value;
        const nextOpts = {
            ...this.state.options,
            date: { ...(this.state.options?.date || {}), filter: preset },
            apply_preset: true,
        };
        await this.reloadReport(nextOpts);
    }

    async onCustomDateChange() {
        const nextOpts = {
            ...this.state.options,
            date: { ...(this.state.options?.date || {}), filter: "custom" },
            apply_preset: false,
        };
        await this.reloadReport(nextOpts);
    }

    async onComparisonChange(ev) {
        const filterVal = ev.target.value;
        const nextOpts = {
            ...this.state.options,
            comparison: {
                filter: filterVal,
                number_period: filterVal === "no_comparison" ? 0 : 1,
            },
        };
        await this.reloadReport(nextOpts);
    }

    async toggleOption(key) {
        const nextOpts = {
            ...this.state.options,
            [key]: !this.state.options?.[key],
        };
        await this.reloadReport(nextOpts);
    }

    async onJournalFilterChange(ev) {
        const jId = ev.target.value ? parseInt(ev.target.value, 10) : null;
        const nextOpts = {
            ...this.state.options,
            selected_journal_ids: jId ? [jId] : [],
        };
        await this.reloadReport(nextOpts);
    }

    async onAnalyticFilterChange(ev) {
        const aId = ev.target.value ? parseInt(ev.target.value, 10) : null;
        const nextOpts = {
            ...this.state.options,
            analytic_account_ids: aId ? [aId] : [],
        };
        await this.reloadReport(nextOpts);
    }

    async onBudgetFilterChange(ev) {
        const bId = ev.target.value ? parseInt(ev.target.value, 10) : null;
        const nextOpts = {
            ...this.state.options,
            selected_budget_ids: bId ? [bId] : [],
        };
        await this.reloadReport(nextOpts);
    }

    async onAccountTypeChange(ev) {
        const nextOpts = {
            ...this.state.options,
            account_type: ev.target.value,
        };
        await this.reloadReport(nextOpts);
    }

    async onSearchChange() {
        const nextOpts = {
            ...this.state.options,
            selected_account_ids: [],
            search: this.state.searchText,
        };
        await this.reloadReport(nextOpts);
    }

    async toggleFold(line) {
        if (!line.unfoldable) return;
        const current = new Set(this.state.options?.unfolded_lines || []);
        if (current.has(line.id)) {
            current.delete(line.id);
        } else {
            current.add(line.id);
        }
        const nextOpts = {
            ...this.state.options,
            unfold_all: false,
            unfolded_lines: [...current],
        };
        await this.reloadReport(nextOpts);
    }

    async openAuditCell(line, cell) {
        if (!cell.auditable) return;
        const act = await this.orm.call(
            "account.report",
            "open_audit_action",
            [
                [this.reportId],
                this.state.options,
                line.id,
                cell.column_group_key,
                cell.expression_label,
            ]
        );
        if (act) {
            await this.action.doAction(act);
        }
    }

    async openAccountGeneralLedger(line) {
        if (!line?.account_id) return;
        const act = await this.orm.call(
            "account.report",
            "open_general_ledger_for_account",
            [this.state.options || {}, line.account_id]
        );
        if (act) {
            await this.action.doAction(act);
        }
    }

    async runCustomButton(btnKey) {
        const act = await this.orm.call(
            "account.report",
            "action_custom_button",
            [[this.reportId], this.state.options, btnKey]
        );
        if (act) {
            await this.action.doAction(act, {
                onClose: async () => {
                    await this.reloadReport();
                },
            });
        }
    }

    openAnnotationModal(line) {
        this.state.annotationModal.open = true;
        this.state.annotationModal.lineKey = line.id;
        this.state.annotationModal.lineName = line.name;
        this.state.annotationModal.text = "";
    }

    async saveAnnotation() {
        const { lineKey, text } = this.state.annotationModal;
        if (!text.trim()) return;
        await this.orm.call("account.report", "save_annotation", [
            this.reportId,
            lineKey,
            this.state.options?.date?.date_to || false,
            text,
        ]);
        this.state.annotationModal.open = false;
        await this.reloadReport();
    }

    async deleteAnnotation(annId) {
        await this.orm.call("account.report", "delete_annotation", [annId]);
        await this.reloadReport();
    }

    downloadExport(kind) {
        const optsJson = encodeURIComponent(JSON.stringify(this.state.options || {}));
        const url = `/ansis_account_reports/report/${kind}?report_id=${this.reportId}&options=${optsJson}`;
        window.open(url, "_blank");
    }

    async openSendWizard() {
        await this.action.doAction({
            type: "ir.actions.act_window",
            name: "Send or Schedule Report",
            res_model: "account.report.send.wizard",
            view_mode: "form",
            views: [[false, "form"]],
            target: "new",
            context: { default_report_id: this.reportId },
        });
    }
}

registry.category("actions").add("ansis_account_report", AccountReportViewer);
