const POWER_FIELDS = { sph: "SPH", cyl: "CYL", add_power: "ADD" };

frappe.ui.form.on("Product Variant", {
	setup(frm) {
		Object.entries(POWER_FIELDS).forEach(([field, powerType]) => {
			frm.set_query(field, () => ({
				filters: { power_type: powerType, is_active: 1 },
				order_by: "sort_order asc",
			}));
		});
	},
});
