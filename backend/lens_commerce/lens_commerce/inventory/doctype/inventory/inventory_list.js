frappe.listview_settings["Inventory"] = {
	onload(list) {
		if (!["Inventory Manager", "Lens Admin", "System Manager"].some((r) => frappe.user.has_role(r))) return;
		list.page.add_inner_button(__("Rebuild from Batches"), () =>
			frappe.call({
				method: "lens_commerce.api.v1.admin.rebuild_inventory",
				freeze: true,
				callback: ({ message }) => {
					frappe.show_alert({ message: __("{0} inventory rows corrected", [message.data.rows_fixed]), indicator: "green" });
					list.refresh();
				},
			}),
		);
	},
};
