frappe.listview_settings["Purchase Order"] = {
	add_fields: ["status"],
	get_indicator(doc) {
		const colors = {
			Draft: "gray",
			Sent: "orange",
			Confirmed: "blue",
			"Partially Confirmed": "yellow",
			Rejected: "red",
			Dispatched: "purple",
			"Partially Received": "cyan",
			Received: "green",
			Closed: "green",
			Cancelled: "red",
		};
		return [__(doc.status), colors[doc.status] || "gray", `status,=,${doc.status}`];
	},
};
