// Warehouse steps for own-stock and Via Warehouse fulfilments (services/fulfilment.py).
// Direct Supplier Ship fulfilments are shipped by the supplier from the Purchase Order.

const ADMIN = "lens_commerce.api.v1.admin";
const WAREHOUSE_ROLES = ["Order Manager", "Inventory Manager", "Lens Admin", "System Manager"];

frappe.ui.form.on("Fulfilment", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Sales Order"), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order), __("View"));
		frm.add_custom_button(__("Shipments"), () => frappe.set_route("List", "Shipment", { fulfilment: frm.doc.name }), __("View"));
		if (frm.doc.fulfilment_method === "Direct Supplier Ship" || !WAREHOUSE_ROLES.some((r) => frappe.user.has_role(r))) return;
		const packable = frm.doc.source_type === "Own Stock" ? ["Pending", "Confirmed"] : ["Received at Warehouse"];
		if (packable.includes(frm.doc.status)) {
			frm.add_custom_button(__("Mark Packed"), () =>
				frappe.call({
					method: `${ADMIN}.pack_fulfilment`,
					args: { fulfilment_name: frm.doc.name },
					freeze: true,
					callback: () => frm.reload_doc(),
				}),
			).addClass("btn-primary");
		}
		if (frm.doc.status === "Packed") {
			frm.add_custom_button(__("Ship"), () => ship_dialog(frm)).addClass("btn-primary");
		}
	},
});

function ship_dialog(frm) {
	const key = frappe.utils.get_random(24); // one key per dialog: a double click cannot ship twice
	const d = new frappe.ui.Dialog({
		title: __("Ship {0}", [frm.doc.name]),
		fields: [
			{ fieldname: "carrier", fieldtype: "Data", label: __("Courier"), reqd: 1 },
			{ fieldname: "tracking_number", fieldtype: "Data", label: __("Tracking number (AWB)"), reqd: 1 },
			{ fieldname: "tracking_url", fieldtype: "Data", options: "URL", label: __("Tracking link") },
			{ fieldname: "expected_delivery", fieldtype: "Date", label: __("Expected delivery") },
		],
		primary_action_label: __("Ship"),
		primary_action(v) {
			frappe.call({
				method: `${ADMIN}.ship_fulfilment`,
				args: { fulfilment_name: frm.doc.name, idempotency_key: key, ...v },
				freeze: true,
				callback: ({ message }) => {
					d.hide();
					frappe.show_alert({ message: __("Shipment {0} created", [message.data.shipment]), indicator: "green" });
					frm.reload_doc();
				},
			});
		},
	});
	d.show();
}
