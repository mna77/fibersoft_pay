frappe.ui.form.on("Payout Batch", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Open in Payments Hub"), () => frappe.set_route("payments-hub", { batch: frm.doc.name }));
	},
});
