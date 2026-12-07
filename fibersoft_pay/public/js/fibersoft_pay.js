// Fibersoft Pay: "Request payment" on sales documents, payment details on suppliers/employees.
(() => {
	const api = (m, a) => frappe.xcall("fibersoft_pay.api." + m, a || {});
	const esc = (s) => frappe.utils.escape_html(s == null ? "" : String(s));
	const money = (n) => "Rs " + Number(n || 0).toLocaleString("en-PK", { maximumFractionDigits: 2 });
	const SELL = ["Sales Invoice", "Sales Order", "Quotation", "POS Invoice"];

	window.fibersoft_pay_share = (l) => {
		const d = new frappe.ui.Dialog({ title: __("Payment link ready"), fields: [{ fieldtype: "HTML", fieldname: "h" }] });
		d.fields_dict.h.$wrapper.html(`<div class="fpay-share">
			<div class="fpay-amt">${money(l.amount - (l.paid || 0))}<small>${esc(l.party_name || "")}${l.reference ? " · " + esc(l.reference) : ""}</small></div>
			<div class="fpay-url"><input class="form-control input-sm" readonly value="${esc(l.url)}"><button class="btn btn-default btn-sm" data-a="copy">${__("Copy")}</button></div>
			<div class="fpay-qr" data-qr></div>
			<div class="fpay-acts"><button class="btn btn-primary btn-sm" data-a="wa">${__("Send on WhatsApp")}</button><button class="btn btn-default btn-sm" data-a="email">${__("Email")}</button><button class="btn btn-default btn-sm" data-a="open">${__("Open pay page")}</button></div>
			<div class="text-muted small" style="margin-top:8px">${__("Customer can pay with JazzCash, Easypaisa, card, Raast or bank transfer. Expires {0}.", [frappe.datetime.str_to_user(l.expires_on)])}</div></div>`);
		const $w = d.fields_dict.h.$wrapper;
		if (l.qr) $w.find("[data-qr]").html(l.qr);
		$w.find('[data-a="copy"]').on("click", () => frappe.utils.copy_to_clipboard(l.url));
		$w.find('[data-a="open"]').on("click", () => window.open(l.url, "_blank"));
		$w.find('[data-a="wa"]').on("click", () => api("send_link", { name: l.name, via: "WhatsApp" }).then((r) => window.open(r.whatsapp, "_blank")));
		$w.find('[data-a="email"]').on("click", () => frappe.prompt({ fieldname: "e", fieldtype: "Data", options: "Email", label: __("Email"), default: l.email, reqd: 1 },
			(v) => api("send_link", { name: l.name, via: "Email", email: v.e }).then(() => frappe.show_alert({ message: __("Email sent"), indicator: "green" }))));
		d.show();
	};

	window.fibersoft_pay_beneficiary = (party_type, party, name, after) => {
		const d = new frappe.ui.Dialog({ title: __("Payment details for {0}", [name || party]), fields: [
			{ fieldname: "method", fieldtype: "Select", label: __("Pay to"), options: ["JazzCash Wallet", "Easypaisa Wallet", "UPaisa Wallet", "Bank Account (IBAN)", "Raast ID", "Other Wallet"], reqd: 1, default: "JazzCash Wallet" },
			{ fieldname: "account_no", fieldtype: "Data", label: __("Wallet number / IBAN / Raast ID"), reqd: 1, description: __("Wallet: 03XXXXXXXXX · IBAN: PK.. (24 characters)") },
			{ fieldname: "beneficiary_name", fieldtype: "Data", label: __("Account title"), reqd: 1, default: name },
			{ fieldname: "bank_name", fieldtype: "Data", label: __("Bank"), depends_on: "eval:doc.method=='Bank Account (IBAN)'" },
			{ fieldname: "cnic", fieldtype: "Data", label: __("CNIC (optional)") }],
			primary_action_label: __("Save"), primary_action: (v) => frappe.xcall("frappe.client.insert", { doc: { doctype: "Pay Beneficiary", party_type, party, is_default: 1, ...v } })
				.then(() => { d.hide(); frappe.show_alert({ message: __("Saved"), indicator: "green" }); after && after(); }) });
		d.show();
	};

	function request(frm) {
		const due = frm.doc.outstanding_amount != null && frm.doc.docstatus === 1 ? frm.doc.outstanding_amount : (frm.doc.rounded_total || frm.doc.grand_total) - (frm.doc.advance_paid || 0);
		const d = new frappe.ui.Dialog({ title: __("Request payment"), fields: [
			{ fieldname: "amount", fieldtype: "Currency", label: __("Amount"), default: due, reqd: 1 },
			{ fieldname: "allow_partial", fieldtype: "Check", label: __("Customer may pay in parts") },
			{ fieldtype: "Column Break" },
			{ fieldname: "contact_mobile", fieldtype: "Data", label: __("Customer mobile"), default: frm.doc.contact_mobile },
			{ fieldname: "contact_email", fieldtype: "Data", options: "Email", label: __("Customer email"), default: frm.doc.contact_email },
			{ fieldname: "expires_in_days", fieldtype: "Int", label: __("Expires after (days)"), default: 7 }],
			primary_action_label: __("Create link"),
			primary_action: (v) => api("request_payment", { reference_doctype: frm.doctype, reference_name: frm.doc.name, ...v }).then((l) => { d.hide(); window.fibersoft_pay_share(l); frm.reload_doc(); }) });
		d.show();
	}

	function show_links(frm) {
		api("links_for", { reference_doctype: frm.doctype, reference_name: frm.doc.name }).then((rows) => {
			if (!rows.length) return;
			const paid = rows.reduce((s, r) => s + (r.paid_amount || 0), 0);
			const live = rows.find((r) => ["Sent", "Draft", "Partly Paid"].includes(r.status));
			const html = `<div class="fpay-strip"><b>${__("Digital payments")}</b> · ${rows.length} ${__("link(s)")}${paid ? ` · <span style="color:#15803d">${__("received")} ${money(paid)}</span>` : ""}
				${live ? ` · <a href="${esc(live.pay_url)}" target="_blank">${__("open link")}</a> (${__("opened {0}×", [live.views || 0])})` : ""}</div>`;
			frm.dashboard.add_comment(html, "blue", true);
		});
	}

	$(document).on("form-refresh", (e, frm) => {
		if (!frm || frm.is_new()) return;
		if (SELL.includes(frm.doctype) && frm.doc.docstatus < 2) {
			const due = frm.doc.docstatus === 1 && frm.doc.outstanding_amount != null ? frm.doc.outstanding_amount : frm.doc.grand_total;
			if (due > 0 && (frm.doctype !== "Sales Invoice" || frm.doc.docstatus === 1)) frm.add_custom_button(__("Request payment"), () => request(frm), __("Create"));
			show_links(frm);
		}
		if (["Supplier", "Employee"].includes(frm.doctype)) {
			frm.add_custom_button(__("Payment details (wallet / bank)"), () => window.fibersoft_pay_beneficiary(frm.doctype, frm.doc.name, frm.doc.supplier_name || frm.doc.employee_name), __("Actions"));
		}
	});
})();
