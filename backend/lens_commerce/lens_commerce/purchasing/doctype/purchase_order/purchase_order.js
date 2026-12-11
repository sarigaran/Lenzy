// Supplier actions on a sent purchase order. All changes go through lens_commerce.api.v1.supplier
// (services/purchasing.py); suppliers cannot edit submitted POs directly.

const API = "lens_commerce.api.v1.supplier";

frappe.ui.form.on("Purchase Order", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1) return;
		const status = frm.doc.status;
		if (status === "Sent") {
			frm.set_intro(__("Confirm the quantities you can supply, or reject the order with a reason."), "blue");
			frm.add_custom_button(__("Confirm"), () => confirm_dialog(frm)).addClass("btn-primary");
			frm.add_custom_button(__("Reject"), () => reject_dialog(frm));
		}
		if (["Confirmed", "Partially Confirmed"].includes(status)) {
			frm.add_custom_button(__("Add Dispatch"), () => dispatch_dialog(frm)).addClass("btn-primary");
		}
		const receivable = ["Confirmed", "Partially Confirmed", "Dispatched", "Partially Received"].concat(
			frm.doc.po_type === "Stock Replenishment" ? ["Sent"] : [],
		);
		const can_receive = ["Inventory Manager", "Lens Admin", "System Manager"].some((r) => frappe.user.has_role(r));
		if (frm.doc.po_type !== "Drop Ship" && receivable.includes(status) && can_receive) {
			frm.add_custom_button(__("Receive"), () => receive_dialog(frm)).addClass("btn-primary");
		}
		if (frm.doc.sales_order && !frappe.user.has_role("Supplier User")) {
			frm.add_custom_button(__("Sales Order"), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order), __("View"));
		}
	},
});

function call(frm, method, args, done) {
	frappe.call({
		method: `${API}.${method}`,
		args: { po: frm.doc.name, ...args },
		freeze: true,
		callback: ({ message }) => {
			done?.(message.data);
			frm.reload_doc();
		},
	});
}

function item_label(row) {
	// variant title (SKU) as rendered in the items grid, plus the supplier's own code
	const title = frappe.utils.get_link_title?.("Product Variant", row.product_variant) || row.product_variant;
	return `${title}${row.supplier_sku ? ` (${row.supplier_sku})` : ""}`;
}

function confirm_dialog(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Confirm Purchase Order"),
		size: "large",
		fields: [
			{ fieldname: "supplier_reference", fieldtype: "Data", label: __("Your order reference") },
			{ fieldname: "expected_dispatch_date", fieldtype: "Date", label: __("Expected dispatch date"), reqd: 1 },
			{
				fieldname: "lines",
				fieldtype: "Table",
				label: __("Quantities you can supply"),
				cannot_add_rows: true,
				cannot_delete_rows: true,
				in_place_edit: true,
				data: frm.doc.items.map((r) => ({ item: r.name, variant: item_label(r), qty: r.qty, confirmed_qty: r.qty })),
				fields: [
					{ fieldname: "item", fieldtype: "Data", hidden: 1 },
					{ fieldname: "variant", fieldtype: "Data", label: __("Item"), read_only: 1, in_list_view: 1, columns: 5 },
					{ fieldname: "qty", fieldtype: "Int", label: __("Ordered"), read_only: 1, in_list_view: 1, columns: 2 },
					{ fieldname: "confirmed_qty", fieldtype: "Int", label: __("Confirm"), in_list_view: 1, columns: 2 },
				],
			},
		],
		primary_action_label: __("Confirm"),
		primary_action(values) {
			const lines = (values.lines || []).map((l) => ({ item: l.item, confirmed_qty: l.confirmed_qty || 0 }));
			call(frm, "confirm_purchase_order", {
				lines: JSON.stringify(lines),
				supplier_reference: values.supplier_reference,
				expected_dispatch_date: values.expected_dispatch_date,
			});
			d.hide();
		},
	});
	d.show();
}

function reject_dialog(frm) {
	frappe.prompt(
		[{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 }],
		({ reason }) => call(frm, "reject_purchase_order", { reason }),
		__("Reject Purchase Order"),
		__("Reject"),
	);
}

function dispatch_dialog(frm) {
	const open = frm.doc.items.filter((r) => (r.confirmed_qty || 0) > (r.dispatched_qty || 0));
	const d = new frappe.ui.Dialog({
		title: __("Add Dispatch"),
		size: "extra-large",
		fields: [
			{ fieldname: "carrier", fieldtype: "Data", label: __("Courier"), reqd: 1 },
			{ fieldname: "tracking_number", fieldtype: "Data", label: __("Tracking / AWB number"), reqd: 1 },
			{ fieldname: "tracking_url", fieldtype: "Data", label: __("Tracking link"), options: "URL" },
			{
				fieldname: "lines",
				fieldtype: "Table",
				label: __("Lines"),
				cannot_add_rows: true,
				in_place_edit: true,
				data: open.map((r) => ({
					item: r.name,
					variant: item_label(r),
					qty: (r.confirmed_qty || 0) - (r.dispatched_qty || 0),
				})),
				fields: [
					{ fieldname: "item", fieldtype: "Data", hidden: 1 },
					{ fieldname: "variant", fieldtype: "Data", label: __("Item"), read_only: 1, in_list_view: 1, columns: 3 },
					{ fieldname: "qty", fieldtype: "Int", label: __("Qty"), in_list_view: 1, columns: 1, reqd: 1 },
					{ fieldname: "batch_no", fieldtype: "Data", label: __("Batch"), in_list_view: 1, columns: 2, reqd: 1 },
					{ fieldname: "manufacturing_date", fieldtype: "Date", label: __("Mfg date"), in_list_view: 1, columns: 2, reqd: 1 },
					{ fieldname: "expiry_date", fieldtype: "Date", label: __("Expiry"), in_list_view: 1, columns: 2, reqd: 1 },
				],
			},
		],
		primary_action_label: __("Dispatch"),
		primary_action(values) {
			const lines = (values.lines || []).filter((l) => l.qty > 0);
			call(frm, "add_dispatch", {
				carrier: values.carrier,
				tracking_number: values.tracking_number,
				tracking_url: values.tracking_url,
				lines: JSON.stringify(lines),
				idempotency_key: d.idempotency_key,
			});
			d.hide();
		},
	});
	d.idempotency_key = frappe.utils.get_random(20); // one per dialog: double clicks do not duplicate
	d.show();
}

function receive_dialog(frm) {
	const open = frm.doc.items.filter((r) => (r.dispatched_qty || r.confirmed_qty || r.qty) > (r.received_qty || 0));
	const d = new frappe.ui.Dialog({
		title: __("Receive Goods"),
		size: "extra-large",
		fields: [
			{ fieldname: "warehouse", fieldtype: "Link", options: "Warehouse", label: __("Warehouse"), default: frm.doc.ship_to_warehouse, reqd: 1,
				get_query: () => ({ filters: { warehouse_type: "Business", is_active: 1 } }) },
			{
				fieldname: "lines",
				fieldtype: "Table",
				label: __("Lines"),
				cannot_add_rows: true,
				in_place_edit: true,
				data: open.map((r) => ({
					item: r.name,
					variant: item_label(r),
					qty: (r.dispatched_qty || r.confirmed_qty || r.qty) - (r.received_qty || 0),
					damaged_qty: 0,
					batch_no: r.batch_no,
					manufacturing_date: r.manufacturing_date,
					expiry_date: r.expiry_date,
				})),
				fields: [
					{ fieldname: "item", fieldtype: "Data", hidden: 1 },
					{ fieldname: "variant", fieldtype: "Data", label: __("Item"), read_only: 1, in_list_view: 1, columns: 3 },
					{ fieldname: "qty", fieldtype: "Int", label: __("Good qty"), in_list_view: 1, columns: 1 },
					{ fieldname: "damaged_qty", fieldtype: "Int", label: __("Damaged"), in_list_view: 1, columns: 1 },
					{ fieldname: "batch_no", fieldtype: "Data", label: __("Batch"), in_list_view: 1, columns: 2, reqd: 1 },
					{ fieldname: "manufacturing_date", fieldtype: "Date", label: __("Mfg date"), in_list_view: 1, columns: 1, reqd: 1 },
					{ fieldname: "expiry_date", fieldtype: "Date", label: __("Expiry"), in_list_view: 1, columns: 2, reqd: 1 },
				],
			},
		],
		primary_action_label: __("Receive"),
		primary_action(values) {
			const lines = (values.lines || []).filter((l) => (l.qty || 0) + (l.damaged_qty || 0) > 0);
			frappe.call({
				method: "lens_commerce.api.v1.admin.receive_purchase_order",
				args: { po: frm.doc.name, warehouse: values.warehouse, lines: JSON.stringify(lines) },
				freeze: true,
				callback: () => frm.reload_doc(),
			});
			d.hide();
		},
	});
	d.show();
}
