// Return workflow buttons. Every step goes through services/returns.py (status is read-only here).

const ADMIN = "lens_commerce.api.v1.admin";
const RETURN_ROLES = ["Order Manager", "Lens Admin", "System Manager"];
const WAREHOUSE_ROLES = RETURN_ROLES.concat(["Inventory Manager"]);
const CONDITIONS = ["Sealed", "Opened", "Damaged"];
const has = (roles) => roles.some((r) => frappe.user.has_role(r));

function act(frm, method, args, done) {
	frappe.call({
		method: `${ADMIN}.${method}`,
		args: { return_request: frm.doc.name, ...args },
		freeze: true,
		callback: ({ message }) => {
			done?.(message.data);
			frm.reload_doc();
		},
	});
}

frappe.ui.form.on("Return Request", {
	refresh(frm) {
		if (frm.is_new()) return;
		const s = frm.doc.status;
		frm.add_custom_button(__("Sales Order"), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order), __("View"));
		frm.add_custom_button(__("Refunds"), () => frappe.set_route("List", "Refund Record", { return_request: frm.doc.name }), __("View"));
		if (has(RETURN_ROLES) && s === "Requested") {
			frm.add_custom_button(__("Approve"), () => act(frm, "approve_return")).addClass("btn-primary");
		}
		if (has(RETURN_ROLES) && ["Requested", "Approved", "Pickup Scheduled"].includes(s)) {
			frm.add_custom_button(__("Reject"), () =>
				frappe.prompt({ fieldname: "reason", fieldtype: "Small Text", label: __("Reason shown to the customer"), reqd: 1 },
					(v) => act(frm, "reject_return", v), __("Reject return")),
			);
		}
		if (has(RETURN_ROLES) && s === "Approved") {
			frm.add_custom_button(__("Schedule Pickup"), () =>
				frappe.prompt(
					[
						{ fieldname: "carrier", fieldtype: "Data", label: __("Courier"), reqd: 1 },
						{ fieldname: "tracking_number", fieldtype: "Data", label: __("Pickup AWB"), reqd: 1 },
						{ fieldname: "tracking_url", fieldtype: "Data", options: "URL", label: __("Tracking link") },
					],
					(v) => act(frm, "schedule_return_pickup", v),
					__("Schedule pickup"),
				),
			).addClass("btn-primary");
		}
		if (has(WAREHOUSE_ROLES) && ["Approved", "Pickup Scheduled"].includes(s)) {
			frm.add_custom_button(__("Receive"), () => lines_dialog(frm, "receive")).addClass("btn-primary");
		}
		if (has(WAREHOUSE_ROLES) && s === "Received") {
			frm.add_custom_button(__("Inspect"), () => lines_dialog(frm, "inspect")).addClass("btn-primary");
		}
		if (has(RETURN_ROLES.concat(["Finance"])) && s === "Inspected" && frm.doc.resolution === "Refund") {
			frm.add_custom_button(__("Create Refund"), () =>
				frappe.prompt(
					[
						{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), default: frm.doc.refund_amount, reqd: 1 },
						{ fieldname: "refund_method", fieldtype: "Select", label: __("Method"), options: ["Bank Transfer", "Original Method", "Store Credit"], default: "Bank Transfer" },
						{ fieldname: "reason", fieldtype: "Small Text", label: __("Note") },
					],
					(v) => act(frm, "create_refund", v, (r) => frappe.show_alert({ message: __("Refund {0} created", [r.refund]), indicator: "green" })),
					__("Create refund"),
				),
			).addClass("btn-primary");
		}
	},
});

function lines_dialog(frm, mode) {
	const receive = mode === "receive";
	const d = new frappe.ui.Dialog({
		title: receive ? __("Receive returned items") : __("Inspect returned items"),
		size: "large",
		fields: [
			{
				fieldname: "help",
				fieldtype: "HTML",
				options: `<p class="text-muted small">${
					receive
						? __("Enter what arrived. Units go into quarantine until inspected.")
						: __("Sealed, in-date units go back to stock; opened or damaged units are written off; units you do not accept stay in quarantine.")
				}</p>`,
			},
			{
				fieldname: "lines",
				fieldtype: "Table",
				cannot_add_rows: true,
				in_place_edit: true,
				data: frm.doc.items.map((r) => ({
					row: r.name,
					item: r.product_variant,
					qty: receive ? r.qty : r.received_qty,
					condition: r.condition,
				})),
				fields: [
					{ fieldname: "row", fieldtype: "Data", hidden: 1 },
					{ fieldname: "item", fieldtype: "Data", label: __("Variant"), read_only: 1, in_list_view: 1 },
					{ fieldname: "qty", fieldtype: "Int", label: receive ? __("Received") : __("Accepted"), in_list_view: 1 },
					{ fieldname: "condition", fieldtype: "Select", options: CONDITIONS, label: __("Condition"), in_list_view: 1 },
				],
			},
			...(receive ? [] : [{ fieldname: "notes", fieldtype: "Small Text", label: __("Inspection notes") }]),
		],
		primary_action_label: receive ? __("Receive into quarantine") : __("Save inspection"),
		primary_action(v) {
			const lines = v.lines.map((l) => (receive ? { row: l.row, qty: l.qty, condition: l.condition } : { row: l.row, accepted_qty: l.qty, condition: l.condition }));
			act(frm, receive ? "receive_return" : "inspect_return", { lines: JSON.stringify(lines), notes: v.notes }, (r) => {
				d.hide();
				if (!receive) frappe.msgprint(__("Restocked {0}, written off {1}, kept in quarantine {2}. Refund due: {3}", [r.restocked || 0, r.written_off || 0, r.held || 0, format_currency(r.refund_amount || 0, "INR")]));
			});
		},
	});
	d.show();
}
