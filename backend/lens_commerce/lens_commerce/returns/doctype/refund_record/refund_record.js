// Finance completes or fails a pending refund (services/returns.py); status is read-only here.

const REFUND_ROLES = ["Finance", "Lens Admin", "System Manager"];

frappe.ui.form.on("Refund Record", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1 || frm.doc.status !== "Pending" || !REFUND_ROLES.some((r) => frappe.user.has_role(r))) return;
		const call = (method, args) =>
			frappe.call({ method: `lens_commerce.api.v1.admin.${method}`, args: { refund: frm.doc.name, ...args }, freeze: true, callback: () => frm.reload_doc() });
		frm.add_custom_button(__("Mark Processed"), () =>
			frappe.prompt(
				frm.doc.refund_method === "Original Method"
					? [{ fieldname: "gateway_refund_id", fieldtype: "Data", label: __("Gateway refund id"), reqd: 1 }]
					: [{ fieldname: "utr_reference", fieldtype: "Data", label: __("Bank reference (UTR)"), reqd: frm.doc.refund_method === "Bank Transfer" }],
				(v) => call("process_refund", v),
				__("Refund sent"),
			),
		).addClass("btn-primary");
		frm.add_custom_button(__("Mark Failed"), () =>
			frappe.prompt({ fieldname: "reason", fieldtype: "Small Text", label: __("Why did it fail?"), reqd: 1 }, (v) => call("fail_refund", v), __("Refund failed")),
		);
	},
});
