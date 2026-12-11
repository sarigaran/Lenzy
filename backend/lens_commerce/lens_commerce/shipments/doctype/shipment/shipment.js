// Courier progress on a shipment. Staff use the admin API; supplier users can update their own
// direct (drop-ship) shipments. Inbound legs are completed by receiving the purchase order.

const STAFF_ROLES = ["Order Manager", "Inventory Manager", "Lens Admin", "System Manager"];
const FLOW = ["Created", "Dispatched", "In Transit", "Out for Delivery", "Delivered"];
const PROBLEMS = ["Delivery Failed", "RTO", "Lost"];
const TERMINAL = ["Delivered", "RTO", "Lost"];

frappe.ui.form.on("Shipment", {
	refresh(frm) {
		if (frm.is_new()) return;
		const staff = STAFF_ROLES.some((r) => frappe.user.has_role(r));
		const supplier = !staff && frappe.user.has_role("Supplier User") && frm.doc.leg === "Supplier to Customer";
		if (staff) {
			frm.add_custom_button(__("Sales Order"), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order), __("View"));
		}
		if ((!staff && !supplier) || TERMINAL.includes(frm.doc.status)) return;
		const inbound = !["Supplier to Customer", "Warehouse to Customer"].includes(frm.doc.leg);
		const at = FLOW.indexOf(frm.doc.status);
		let options = FLOW.slice(at < 0 ? 2 : at + 1).concat(PROBLEMS);
		if (inbound) options = options.filter((s) => s !== "Delivered");
		if (supplier) options = options.filter((s) => ["In Transit", "Out for Delivery", "Delivered", "Delivery Failed"].includes(s));
		frm.add_custom_button(__("Update Tracking"), () => {
			const d = new frappe.ui.Dialog({
				title: __("Update {0}", [frm.doc.name]),
				fields: [
					{ fieldname: "status", fieldtype: "Select", label: __("Status"), options, reqd: 1 },
					{ fieldname: "event_time", fieldtype: "Datetime", label: __("When"), default: frappe.datetime.now_datetime() },
					{ fieldname: "location", fieldtype: "Data", label: __("Location") },
					{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks") },
				],
				primary_action_label: __("Update"),
				primary_action(v) {
					frappe.call({
						method: `lens_commerce.api.v1.${supplier ? "supplier" : "admin"}.update_shipment`,
						args: { shipment: frm.doc.name, ...v },
						freeze: true,
						callback: ({ message }) => {
							d.hide();
							const s = message.data.order_status;
							if (s) frappe.show_alert({ message: __("Order is {0}", [__(s)]), indicator: "blue" });
							frm.reload_doc();
						},
					});
				},
			});
			d.show();
		}).addClass("btn-primary");
	},
});
