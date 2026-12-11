// Optometrist review form: Start review → checklist → Approve / Needs Info / Reject.
// Status changes go through lens_commerce.api.v1.admin (services/rx_verification.py).

const OPEN = ["Pending", "Under Review"];
const CHECKLIST = ["legible", "within_validity", "prescriber_details_present", "values_match_order"];
const ACTION_LABELS = { Approved: __("Approve"), "Needs Info": __("Request Info"), Rejected: __("Reject") };

frappe.ui.form.on("Prescription Verification", {
	refresh(frm) {
		if (frm.is_new()) return;
		render_match(frm);

		frm.add_custom_button(__("View Prescription File"), () => {
			const url = `/api/method/lens_commerce.api.v1.prescriptions.download?prescription=${encodeURIComponent(
				frm.doc.prescription,
			)}`;
			window.open(url, "_blank", "noopener");
		});

		if (!OPEN.includes(frm.doc.status)) return;
		frm.set_intro(
			frm.doc.status === "Pending"
				? __("Start the review, then check the file and complete the checklist.")
				: __("Check the file, prescriber details and the order lines below, then decide."),
			"blue",
		);

		if (frm.doc.status === "Pending") {
			frm.add_custom_button(__("Start Review"), () => act(frm, "start_rx_review", {})).addClass("btn-primary");
			return;
		}
		frm.add_custom_button(__("Approve"), () => decide(frm, "Approved"), __("Decide"));
		frm.add_custom_button(__("Needs Info"), () => decide(frm, "Needs Info"), __("Decide"));
		frm.add_custom_button(__("Reject"), () => decide(frm, "Rejected"), __("Decide"));
	},
});

function act(frm, method, args) {
	const run = () =>
		frappe.call({
			method: `lens_commerce.api.v1.admin.${method}`,
			args: { verification: frm.doc.name, ...args },
			freeze: true,
			callback: () => frm.reload_doc(),
		});
	return frm.is_dirty() ? frm.save().then(run) : run();
}

function decide(frm, decision) {
	const needs_notes = decision !== "Approved";
	frappe.prompt(
		[
			{
				fieldname: "notes",
				fieldtype: "Small Text",
				label: needs_notes ? __("Message to the customer") : __("Notes (required if the order does not match)"),
				reqd: needs_notes ? 1 : 0,
				default: frm.doc.notes,
			},
		],
		({ notes }) => {
			const checklist = {};
			CHECKLIST.forEach((f) => (checklist[f] = frm.doc[f] ? 1 : 0));
			act(frm, "decide_rx_verification", { decision, notes, checklist: JSON.stringify(checklist) });
		},
		ACTION_LABELS[decision],
		ACTION_LABELS[decision],
	);
}

function render_match(frm) {
	frappe.call({
		method: "lens_commerce.api.v1.admin.rx_match_report",
		type: "GET",
		args: { verification: frm.doc.name },
		callback: ({ message }) => {
			const data = message.data;
			const rx = data.prescription;
			let html = `<div class="small">
				<p><b>${__("Prescription")}:</b> ${frappe.utils.escape_html(rx.prescription_type)} ·
				${__("dated")} ${frappe.datetime.str_to_user(rx.prescription_date)} ·
				${__("valid till")} ${frappe.datetime.str_to_user(rx.expiry_date)} ·
				${frappe.utils.escape_html(rx.status)}${rx.has_file ? "" : ` · <span class="text-danger">${__("no file")}</span>`}</p>`;
			if (rx.prescription_type === "Spectacle") {
				html += `<p class="text-danger">${__(
					"Spectacle prescription: do not convert to contact lens powers here. Use Needs Info.",
				)}</p>`;
			}
			if (!data.order) {
				html += `<p class="text-muted">${__("Not linked to an order: review the prescription only.")}</p>`;
			} else if (!data.issues.length) {
				html += `<p class="text-success">${__("Order {0}: every lens line matches the prescription.", [data.order])}</p>`;
			} else {
				html += `<p>${__("Order {0} differs from the prescription:", [data.order])}</p>
				<table class="table table-bordered table-sm"><thead><tr>
				<th>${__("Product")}</th><th>${__("Eye")}</th><th>${__("Parameter")}</th>
				<th>${__("Ordered")}</th><th>${__("Prescription")}</th></tr></thead><tbody>`;
				data.issues.forEach((i) => {
					const cls = i.severity === "error" ? "text-danger" : "text-warning";
					html += `<tr class="${cls}"><td>${frappe.utils.escape_html(i.product)}</td><td>${i.eye}</td>
					<td>${i.param}</td><td>${i.ordered ?? "–"}</td><td>${i.rx ?? "–"}</td></tr>`;
				});
				html += "</tbody></table>";
			}
			html += "</div>";
			frm.dashboard.clear_headline();
			frm.dashboard.set_headline_alert(html);
		},
	});
}
