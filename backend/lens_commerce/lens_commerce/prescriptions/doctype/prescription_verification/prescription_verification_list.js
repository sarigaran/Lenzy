frappe.listview_settings["Prescription Verification"] = {
	add_fields: ["status"],
	filters: [["status", "in", ["Pending", "Under Review"]]],
	get_indicator(doc) {
		const colors = {
			Pending: "orange",
			"Under Review": "blue",
			"Needs Info": "yellow",
			Approved: "green",
			Rejected: "red",
		};
		return [__(doc.status), colors[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
