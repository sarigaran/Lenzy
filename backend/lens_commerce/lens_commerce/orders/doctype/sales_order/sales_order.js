// Order actions. Statuses change only through the order state machine (services/order_state_machine.py):
// routing and fulfilment progress move the order automatically; "Change Status" is for manual moves.

const ADMIN = "lens_commerce.api.v1.admin";
const ORDER_ROLES = ["Order Manager", "Lens Admin", "System Manager"];
const ROUTABLE = ["Processing", "Supplier Assigned", "Purchase Order Created", "Confirmed"];

frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		const view = __("View");
		frm.add_custom_button(__("Fulfilments"), () => frappe.set_route("List", "Fulfilment", { sales_order: frm.doc.name }), view);
		frm.add_custom_button(__("Shipments"), () => frappe.set_route("List", "Shipment", { sales_order: frm.doc.name }), view);
		frm.add_custom_button(__("Purchase Orders"), () => frappe.set_route("List", "Purchase Order", { sales_order: frm.doc.name }), view);
		frm.add_custom_button(__("Status History"), () => frappe.set_route("List", "Order Status History", { sales_order: frm.doc.name }), view);
		if (!ORDER_ROLES.some((r) => frappe.user.has_role(r))) return;

		if (ROUTABLE.includes(frm.doc.status)) {
			frm.add_custom_button(__("Route Order"), () => route(frm)).addClass(frm.doc.status === "Processing" ? "btn-primary" : "");
		}
		frm.add_custom_button(__("Change Status"), () => change_status(frm), __("Actions"));
		frm.add_custom_button(__("Recompute Status"), () =>
			frappe.call({
				method: `${ADMIN}.recompute_order_status`,
				args: { order: frm.doc.name },
				freeze: true,
				callback: ({ message }) => {
					frappe.show_alert({ message: __("Order is {0}", [__(message.data.status)]), indicator: "blue" });
					frm.reload_doc();
				},
			}),
		__("Actions"));
	},
});

function route(frm) {
	frappe.call({
		method: `${ADMIN}.supplier_options`,
		type: "GET",
		args: { order: frm.doc.name },
		callback: ({ message }) => {
			const lines = message.data;
			const rows = lines
				.map((l) => {
					const best = l.suppliers[0];
					return `<li>${frappe.utils.escape_html(l.sku || l.variant)} × ${l.qty}: ${
						best ? frappe.utils.escape_html(best.supplier_name || best.supplier) : `<span class="text-danger">${__("no supplier")}</span>`
					}</li>`;
				})
				.join("");
			const intro = lines.length
				? `${__("Own stock is used first. Lines not in stock go to:")}<ul>${rows}</ul>`
				: __("Every line is covered by reserved stock or an open purchase order. Create missing own-stock fulfilments?");
			frappe.confirm(intro, () =>
				frappe.call({
					method: `${ADMIN}.route_order`,
					args: { order: frm.doc.name },
					freeze: true,
					callback: ({ message }) => {
						const r = message.data;
						const msg = __("{0} own-stock fulfilments, {1} purchase orders", [r.own_fulfilments.length, r.purchase_orders.length]);
						frappe.show_alert({ message: msg, indicator: r.unassigned.length ? "orange" : "green" });
						if (r.unassigned.length) frappe.msgprint(__("{0} lines have no supplier; see the order comments.", [r.unassigned.length]));
						frm.reload_doc();
					},
				}),
			);
		},
	});
}

function change_status(frm) {
	frappe.call({
		method: `${ADMIN}.order_transitions`,
		type: "GET",
		args: { order: frm.doc.name },
		callback: ({ message }) => {
			const t = message.data;
			if (!t.next.length && !t.force.length) {
				frappe.msgprint(__("No manual status change is possible from {0}.", [__(t.current)]));
				return;
			}
			const d = new frappe.ui.Dialog({
				title: __("Change status from {0}", [__(t.current)]),
				fields: [
					{ fieldname: "force", fieldtype: "Check", label: __("Force (Lens Admin, skips checks)"), hidden: !t.force.length,
						onchange: () => d.set_df_property("status", "options", d.get_value("force") ? t.force : t.next) },
					{ fieldname: "status", fieldtype: "Select", label: __("New status"), options: t.next.length ? t.next : t.force, reqd: 1 },
					{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), mandatory_depends_on: "eval:doc.force" },
				],
				primary_action_label: __("Change Status"),
				primary_action(v) {
					frappe.call({
						method: `${ADMIN}.set_order_status`,
						args: { order: frm.doc.name, status: v.status, reason: v.reason, force: v.force ? 1 : 0 },
						freeze: true,
						callback: () => {
							d.hide();
							frm.reload_doc();
						},
					});
				},
			});
			if (!t.next.length) d.set_value("force", 1);
			d.show();
		},
	});
}
