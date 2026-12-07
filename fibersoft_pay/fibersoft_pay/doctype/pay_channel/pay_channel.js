frappe.ui.form.on("Pay Channel", {
	refresh(frm) {
		if (!frm.is_new()) frm.add_custom_button(__("Test connection"), () =>
			frappe.call({ method: "fibersoft_pay.api.test_channel", args: { name: frm.doc.name }, freeze: true }).then((r) => {
				frappe.show_alert({ message: r.message.message, indicator: r.message.ok ? "green" : "red" }, 8);
				frm.reload_doc();
			}));
		frm.add_custom_button(__("Payments Hub"), () => frappe.set_route("payments-hub"));
		const urls = {
			JazzCash: `${location.origin}/api/method/fibersoft_pay.public.back`,
			PayFast: `${location.origin}/api/method/fibersoft_pay.public.notify`,
			Safepay: `${location.origin}/api/method/fibersoft_pay.public.safepay_webhook`,
		};
		if (urls[frm.doc.provider]) frm.set_intro(`${__("Give this URL to the platform if asked")}: <code>${urls[frm.doc.provider]}</code>`, "blue");
		else frm.set_intro("");
	},
	provider(frm) { frm.trigger("refresh"); },
});
