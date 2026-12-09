frappe.ui.form.on("Product", {
	setup(frm) {
		frm.set_query("category", () => ({ filters: { is_group: 0, is_active: 1 } }));
	},

	refresh(frm) {
		if (frm.is_new()) return;

		frm.add_custom_button(__("Variants"), () => {
			frappe.set_route("List", "Product Variant", { product: frm.doc.name });
		});

		if (frm.doc.product_type === "Contact Lens") {
			if (frm.doc.lens_specification) {
				frm.add_custom_button(__("Lens Specification"), () => {
					frappe.set_route("Form", "Lens Specification", frm.doc.lens_specification);
				});
			} else {
				frm.add_custom_button(__("Create Lens Specification"), () => {
					frappe.new_doc("Lens Specification", { product: frm.doc.name });
				});
			}
		}
	},
});
