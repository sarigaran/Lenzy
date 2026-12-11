// Stock quantities change only through the stock ledger (services/allocation.py, services/inventory.py).

frappe.ui.form.on("Stock Batch", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Stock Movements"), () =>
			frappe.set_route("List", "Stock Movement", { stock_batch: frm.doc.name }),
		);
		if (!["Inventory Manager", "Lens Admin", "System Manager"].some((r) => frappe.user.has_role(r))) return;
		frm.add_custom_button(__("Adjust Stock"), () => {
			frappe.prompt(
				[
					{ fieldname: "adjustment", fieldtype: "Select", label: __("Type"), options: "Count Gain\nCount Loss\nDamage", reqd: 1 },
					{ fieldname: "qty", fieldtype: "Int", label: __("Quantity"), reqd: 1 },
					{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
				],
				(v) =>
					frappe.call({
						method: "lens_commerce.api.v1.admin.adjust_stock",
						args: { stock_batch: frm.doc.name, ...v },
						freeze: true,
						callback: () => frm.reload_doc(),
					}),
				__("Adjust Stock"),
				__("Save"),
			);
		});
		frm.add_custom_button(__("Check Ledger"), () =>
			frappe.call({
				method: "lens_commerce.api.v1.admin.check_stock_ledger",
				type: "GET",
				args: { stock_batch: frm.doc.name },
				callback: ({ message }) => {
					const problems = message.data;
					if (!problems.length) frappe.show_alert({ message: __("Batch matches the stock ledger"), indicator: "green" });
					else frappe.msgprint(problems[0].issues.map((i) => frappe.utils.escape_html(i)).join("<br>"), __("Ledger mismatch"));
				},
			}),
		);
	},
});
