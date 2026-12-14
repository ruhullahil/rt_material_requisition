import { _t } from "@web/core/l10n/translation";
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

export class RequisitionDashboard extends Component {
    static template = "material_requisition_request.RequisitionDashboard";
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.data = await this.orm.call("material.requisition", "get_dashboard_data", []);
    }

    get cards() {
        const { counts, is_approver } = this.state.data;
        return [
            {
                key: "draft",
                label: is_approver ? _t("Waiting Approval") : _t("Draft"),
                count: counts.draft,
                color: "text-warning",
                icon: "fa-hourglass-half",
            },
            { key: "approved", label: _t("Approved"), count: counts.approved, color: "text-primary", icon: "fa-check" },
            { key: "pending", label: _t("Not Delivered"), count: counts.pending, color: "text-danger", icon: "fa-truck" },
            { key: "partial", label: _t("Partially Delivered"), count: counts.partial, color: "text-info", icon: "fa-adjust" },
            { key: "done", label: _t("Fully Delivered"), count: counts.done, color: "text-success", icon: "fa-check-circle" },
            { key: "mine", label: _t("My Requisitions"), count: counts.mine, color: "text-secondary", icon: "fa-user" },
        ];
    }

    openList(name, domain) {
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: "material.requisition",
            views: [[false, "list"], [false, "form"]],
            domain,
        });
    }

    openCard(card) {
        this.openList(card.label, this.state.data.domains[card.key]);
    }

    openWaiting() {
        this.openList(this.waitingTitle, this.state.data.waiting_domain);
    }

    openRequisition(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "material.requisition",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    get waitingTitle() {
        return this.state.data.is_approver ? _t("Waiting for your approval") : _t("My draft requisitions");
    }
}

registry.category("actions").add("material_requisition_dashboard", RequisitionDashboard);
