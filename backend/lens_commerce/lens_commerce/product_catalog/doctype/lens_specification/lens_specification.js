frappe.ui.form.on("Lens Specification", {
	refresh(frm) {
		if (frm.is_new()) return;

		frm.add_custom_button(__("Generate Variants"), () => {
			frappe.call({
				method: "lens_commerce.api.v1.admin.preview_variants",
				args: { spec: frm.doc.name },
				callback: ({ message }) => {
					const { total, existing } = message.data;
					frappe.confirm(
						__("{0} combinations from this specification ({1} variants already exist). Create the missing ones?", [
							total,
							existing,
						]),
						() => generate(frm),
					);
				},
			});
		});

		frm.add_custom_button(__("View Variants"), () => {
			frappe.set_route("List", "Product Variant", { product: frm.doc.product });
		});
	},
});

function generate(frm) {
	frappe.call({
		method: "lens_commerce.api.v1.admin.generate_variants",
		args: { spec: frm.doc.name },
		freeze: true,
		freeze_message: __("Generating variants..."),
		callback: ({ message }) => {
			const data = message.data;
			if (data.queued) {
				frappe.show_alert({
					message: __("{0} combinations queued. You will be notified when done.", [data.total]),
					indicator: "blue",
				});
				return;
			}
			frappe.show_alert({
				message: __("Created {0}, skipped {1} existing", [data.created, data.skipped]),
				indicator: "green",
			});
		},
	});
}

frappe.realtime.on("lens_variants_generated", (data) => {
	frappe.show_alert({
		message: __("Variants ready for {0}: created {1}, skipped {2}", [data.spec, data.created, data.skipped]),
		indicator: "green",
	});
});
