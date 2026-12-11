// Purchasing actions on an order. Order statuses change only through the order state machine.

const PURCHASING_ROLES = ["Order Manager", "Purchase Manager", "Lens Admin", "System Manager"];
const OPEN = ["Processing", "Supplier Assigned", "Purchase Order Created", "Confirmed"];

frappe.ui.form.on("Sales Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		frm.add_custom_button(__("Purchase Orders"), () => frappe.set_route("List", "Purchase Order", { sales_order: frm.doc.name }), __("View"));
		if (!OPEN.includes(frm.doc.status) || !PURCHASING_ROLES.some((r) => frappe.user.has_role(r))) return;
		frm.add_custom_button(__("Create Purchase Orders"), () => {
			frappe.call({
				method: "lens_commerce.api.v1.admin.supplier_options",
				type: "GET",
				args: { order: frm.doc.name },
				callback: ({ message }) => {
					const lines = message.data;
					if (!lines.length) {
						frappe.msgprint(__("Every line is covered by own stock or an open purchase order."));
						return;
					}
					const rows = lines
						.map((l) => {
							const best = l.suppliers[0];
							return `<li>${frappe.utils.escape_html(l.sku || l.variant)} × ${l.qty}: ${
								best ? frappe.utils.escape_html(best.supplier_name || best.supplier) : `<span class="text-danger">${__("no supplier")}</span>`
							}</li>`;
						})
						.join("");
					frappe.confirm(`${__("Raise purchase orders for:")}<ul>${rows}</ul>`, () =>
						frappe.call({
							method: "lens_commerce.api.v1.admin.create_purchase_orders",
							args: { order: frm.doc.name },
							freeze: true,
							callback: ({ message }) => {
								const r = message.data;
								frappe.show_alert({ message: __("{0} purchase orders sent", [r.purchase_orders.length]), indicator: "green" });
								frm.reload_doc();
							},
						}),
					);
				},
			});
		});
	},
});
