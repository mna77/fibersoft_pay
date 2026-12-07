frappe.ui.form.on("Pay Link", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.add_custom_button(__("Copy link"), () => frappe.utils.copy_to_clipboard(frm.doc.pay_url));
		frm.add_custom_button(__("Open pay page"), () => window.open(frm.doc.pay_url, "_blank"));
		if (["Draft", "Sent", "Partly Paid"].includes(frm.doc.status)) {
			frm.add_custom_button(__("WhatsApp"), () => frappe.call("fibersoft_pay.api.send_link", { name: frm.doc.name, via: "WhatsApp" }).then((r) => { window.open(r.message.whatsapp, "_blank"); frm.reload_doc(); }), __("Send"));
			frm.add_custom_button(__("Email"), () => frappe.call({ method: "fibersoft_pay.api.send_link", args: { name: frm.doc.name, via: "Email" }, freeze: true }).then(() => { frappe.show_alert(__("Sent")); frm.reload_doc(); }), __("Send"));
			frm.add_custom_button(__("Cancel link"), () => frappe.call("fibersoft_pay.api.cancel_link", { name: frm.doc.name }).then(() => frm.reload_doc()), __("Send"));
		}
	},
});
