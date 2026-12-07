// Payments Hub — collections, receipts to verify, payment links, payouts, channels.
frappe.pages["payments-hub"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Payments Hub"), single_column: true });
	$(wrapper).addClass("fph-page");
	wrapper.hub = new PaymentsHub(page);
};
frappe.pages["payments-hub"].on_page_show = (w) => w.hub && w.hub.show();

const FPH_I = {
	wallet: '<path d="M20 12V8H6a2 2 0 0 1-2-2c0-1.1.9-2 2-2h12v4"/><path d="M4 6v12c0 1.1.9 2 2 2h14v-4"/><path d="M18 12a2 2 0 0 0 0 4h4v-4z"/>',
	chart: '<path d="M3 3v18h18"/><path d="M7 15l4-4 3 3 5-6"/>', check: '<path d="M20 6L9 17l-5-5"/>', x: '<path d="M18 6L6 18M6 6l12 12"/>',
	receipt: '<path d="M4 2v20l3-2 3 2 3-2 3 2 3-2 1 1V2l-1 1-3-2-3 2-3-2-3 2-3-2z"/><path d="M8 7h8M8 11h8M8 15h5"/>',
	link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
	send: '<path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4z"/>', plug: '<path d="M12 22v-5M9 8V2M15 8V2M18 8v4a6 6 0 0 1-12 0V8z"/>',
	clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>', coins: '<circle cx="8" cy="8" r="6"/><path d="M18.1 10.4A6 6 0 1 1 10.3 18M7 6h1v4M16.7 13.9l.7.7-2.8 2.8"/>',
	pct: '<path d="M19 5L5 19"/><circle cx="6.5" cy="6.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/>', copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
	plus: '<path d="M12 5v14M5 12h14"/>', refresh: '<path d="M23 4v6h-6M1 20v-6h6"/><path d="M3.5 9a9 9 0 0 1 14.9-3.4L23 10M1 14l4.6 4.4A9 9 0 0 0 20.5 15"/>',
	out: '<path d="M7 17L17 7M7 7h10v10"/>', down: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>', up: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>',
	shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>', gear: '<circle cx="12" cy="12" r="3"/><path d="M12 1v3M12 20v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M1 12h3M20 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/>',
	wa: '<path d="M21 11.5a8.4 8.4 0 0 1-12.5 7.4L3 21l2.1-5.4A8.4 8.4 0 1 1 21 11.5z"/>', users: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
};
const fphI = (n) => `<svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${FPH_I[n] || ""}</svg>`;
const fphEsc = (s) => frappe.utils.escape_html(s == null ? "" : String(s));
const fphApi = (m, a) => frappe.xcall("fibersoft_pay.api." + m, a || {});
const fphMoney = (n) => "Rs " + Number(n || 0).toLocaleString("en-PK", { maximumFractionDigits: 0 });
const fphCls = (s) => String(s || "").replace(/\s+/g, "-");
const FPH_P = { JazzCash: ["#c8102e", "JC"], Easypaisa: ["#16a34a", "EP"], PayFast: ["#1d4ed8", "PF"], Safepay: ["#4338ca", "SP"], Manual: ["#0f766e", "M"], "Payout API": ["#7c3aed", "API"],
	UPaisa: ["#f97316", "UP"], Raast: ["#1e3a8a", "R"], "Bank Transfer": ["#0f766e", "BK"] };

class PaymentsHub {
	constructor(page) {
		this.page = page;
		this.tab = "overview";
		this.days = 30;
		this.$root = $('<div class="fph"></div>').appendTo(page.main);
		frappe.realtime.off("fibersoft_pay_update");
		frappe.realtime.on("fibersoft_pay_update", (d) => {
			if (d.status === "Success") frappe.show_alert({ message: __("Payment received: {0} via {1}", [fphMoney(d.amount), d.provider]), indicator: "green" }, 8);
			if (d.proof) frappe.show_alert({ message: __("New receipt to verify: {0}", [fphMoney(d.amount)]), indicator: "orange" }, 8);
			this.load();
		});
		this.load();
	}

	show() {
		const ro = frappe.route_options || {};
		frappe.route_options = null;
		if (ro.batch) { this.tab = "payouts"; this.load().then(() => this.open_batch(ro.batch)); }
	}

	load() {
		return fphApi("hub", { days: this.days }).then((d) => { this.d = d; this.render(); });
	}

	pb(p, lg) {
		const [c, t] = FPH_P[p] || ["#64748b", (p || "?").slice(0, 2).toUpperCase()];
		return `<span class="fph-pb ${lg ? "lg" : ""}" style="background:${c}" title="${fphEsc(p)}">${t}</span>`;
	}

	render() {
		const d = this.d, k = d.kpi;
		const tab = (t, ic, l, n) => `<button class="fph-tab ${this.tab === t ? "on" : ""}" data-tab="${t}">${fphI(ic)}${l}${n ? `<span class="n">${n}</span>` : ""}</button>`;
		this.$root.html(`<div class="fph-head"><div><h3><span class="logo">${fphI("wallet")}</span>${__("Payments Hub")}</h3><p>${__("JazzCash, Easypaisa, UPaisa, Raast, cards and bank transfers — collected and paid out in one place.")}</p></div>
			<div class="row2"><button class="fph-btn" data-act="refresh">${fphI("refresh")}</button><button class="fph-btn pri" data-act="link">${fphI("link")}${__("New payment link")}</button>
			${d.manager ? `<button class="fph-btn" data-act="payout">${fphI("send")}${__("New payout")}</button>` : ""}</div></div>
			<div class="fph-tabs">${tab("overview", "chart", __("Overview"))}${tab("proofs", "receipt", __("Verify receipts"), k.pending_proofs)}${tab("links", "link", __("Payment links"))}${tab("payouts", "send", __("Payouts"), k.payouts_waiting)}${tab("channels", "plug", __("Channels"))}</div>
			<div data-body></div>`);
		this.$root.find("[data-tab]").on("click", (e) => { this.tab = e.currentTarget.dataset.tab; this.render(); });
		this.$root.find('[data-act="refresh"]').on("click", () => this.load());
		this.$root.find('[data-act="link"]').on("click", () => this.new_link());
		this.$root.find('[data-act="payout"]').on("click", () => this.new_payout());
		this.$b = this.$root.find("[data-body]");
		this["t_" + this.tab]();
	}

	empty(ic, t, s) { return `<div class="fph-empty">${fphI(ic)}<b>${t}</b><div>${s || ""}</div></div>`; }

	// --------------------------------------------------------------- overview
	t_overview() {
		const d = this.d, k = d.kpi;
		const kpi = (ic, c, bg, v, l, s, go) => `<div class="fph-kpi" ${go ? `data-go="${go}"` : ""}><span class="ic" style="background:${bg};color:${c}">${fphI(ic)}</span><div class="v">${v}</div><div class="k">${l}</div><div class="s">${s || ""}</div></div>`;
		const maxA = Math.max(1, ...d.providers.map((p) => p.amount));
		this.$b.html(`<div class="fph-kpis">
				${kpi("coins", "#0f766e", "#f0fdfa", fphMoney(k.collected), __("Collected"), __("{0} payments · last {1} days", [k.count, d.days]))}
				${kpi("clock", "#2563eb", "#eff6ff", fphMoney(k.today), __("Today"), __("avg {0} per payment", [fphMoney(k.avg)]))}
				${kpi("pct", "#15803d", "#f0fdf4", k.success_rate + "%", __("Success rate"), __("of completed attempts"))}
				${kpi("link", "#7c3aed", "#f5f3ff", fphMoney(k.open_amount), __("Waiting in open links"), __("{0} links", [k.open_links]), "links")}
				${kpi("receipt", "#b45309", "#fffbeb", k.pending_proofs, __("Receipts to verify"), __("UPaisa, Raast, bank"), "proofs")}
				${kpi("send", "#be123c", "#fff1f2", fphMoney(k.payouts_amount), __("Payouts in progress"), __("{0} awaiting approval", [k.payouts_waiting]), "payouts")}
			</div>
			<div class="fph-grid"><div class="fph-card"><h4><span class="ic">${fphI("chart")}</span>${__("Money received per day")}<span class="rt"><select class="fph-in" data-days style="width:auto;height:26px">${[7, 30, 90].map((x) => `<option value="${x}" ${x === d.days ? "selected" : ""}>${__("{0} days", [x])}</option>`).join("")}</select></span></h4><div data-chart></div></div>
			<div class="fph-card"><h4><span class="ic">${fphI("wallet")}</span>${__("By platform")}</h4>${d.providers.length ? `<div class="fph-bars">${d.providers.map((p) => `<div class="br"><span class="nm">${this.pb(p.provider)}${fphEsc(p.provider === "Manual" ? __("Transfers") : p.provider)}</span><div class="tr"><i style="width:${(100 * p.amount) / maxA}%;background:${(FPH_P[p.provider] || ["#0f766e"])[0]}"></i></div><span class="vv">${fphMoney(p.amount)}<span class="mu" style="font-weight:500"> · ${p.count}</span></span></div>`).join("")}</div>` : this.empty("wallet", __("No payments yet"), __("Send a payment link to get started."))}
				<div class="mu" style="margin-top:8px">${__("Gateway fees")}: <b>${fphMoney(k.fees)}</b></div></div></div>
			<div class="fph-card"><h4><span class="ic">${fphI("receipt")}</span>${__("Latest transactions")}<span class="rt">${["", "Success", "Pending", "Failed"].map((s) => `<button class="fph-btn sm ${(this.txf || "") === s ? "pri" : ""}" data-txf="${s}">${s ? __(s) : __("All")}</button>`).join("")}<a class="fph-btn sm" href="/app/pay-transaction">${__("View all")}</a></span></h4><div class="fph-tablewrap" data-txt>${this.tx_table(this.tx_rows())}</div></div>`);
		this.$b.find("[data-txf]").on("click", (e) => { this.txf = e.currentTarget.dataset.txf; this.t_overview(); });
		this.$b.find("[data-go]").on("click", (e) => { this.tab = e.currentTarget.dataset.go; this.render(); });
		this.$b.find("[data-days]").on("change", (e) => { this.days = +e.target.value; this.load(); });
		this.bind_tx();
		const tr = d.trend, step = Math.max(1, Math.ceil(tr.length / 12));
		try {
			new frappe.Chart(this.$b.find("[data-chart]")[0], { type: "bar", height: 230, colors: ["#14b8a6"],
				data: { labels: tr.map((t, i) => (i % step === 0 ? moment(t.date).format("D MMM") : "")), datasets: [{ name: __("Received"), values: tr.map((t) => t.amount) }] },
				axisOptions: { xIsSeries: 1, shortenYAxisNumbers: 1 }, barOptions: { spaceRatio: 0.35 }, tooltipOptions: { formatTooltipY: (v) => fphMoney(v) } });
		} catch (e) { /* ignore */ }
	}

	tx_rows() {
		const f = this.txf || "";
		const match = (t) => !f || t.status === f || (f === "Pending" && ["Initiated", "Pending", "Awaiting Verification"].includes(t.status)) || (f === "Failed" && ["Failed", "Rejected"].includes(t.status));
		return this.d.transactions.filter(match).slice(0, 15);
	}

	tx_table(rows) {
		if (!rows.length) return this.empty("receipt", __("No transactions yet"), "");
		return `<table class="fph-table"><thead><tr><th>${__("When")}</th><th>${__("Customer")}</th><th class="hm">${__("For")}</th><th>${__("Platform")}</th><th class="num">${__("Amount")}</th><th>${__("Status")}</th><th class="hm">${__("Reference")}</th><th></th></tr></thead><tbody>
			${rows.map((t) => `<tr><td style="white-space:nowrap">${moment(t.creation).format("D MMM, h:mm A")}</td><td>${fphEsc(t.party_name || "—")}</td><td class="hm">${t.reference_name ? `<a href="/app/${frappe.router.slug(t.reference_doctype)}/${encodeURIComponent(t.reference_name)}">${fphEsc(t.reference_name)}</a>` : fphEsc(t.link || "")}</td>
				<td><span class="row2" style="flex-wrap:nowrap">${this.pb(t.provider)}<span class="mu">${fphEsc(t.method || "")}</span></span></td><td class="num"><b>${fphMoney(t.amount)}</b></td>
				<td><span class="fph-pill ${fphCls(t.status)}" title="${fphEsc(t.message || "")}">${__(t.status)}</span></td><td class="hm mu">${fphEsc(t.provider_ref || t.proof_reference || "")}</td>
				<td class="num">${["Pending", "Initiated"].includes(t.status) && t.provider !== "Manual" ? `<button class="fph-btn sm" data-check="${t.name}" title="${__("Ask the platform for the latest status")}">${fphI("refresh")}</button>` : ""}<a class="fph-btn sm" href="/app/pay-transaction/${t.name}">${fphI("out")}</a></td></tr>`).join("")}</tbody></table>`;
	}

	bind_tx() {
		this.$b.find("[data-check]").on("click", (e) => fphApi("check_txn", { txn: e.currentTarget.dataset.check }).then((t) => { frappe.show_alert(`${__(t.status)} · ${fphEsc(t.message || "")}`); this.load(); }));
	}

	// --------------------------------------------------------------- receipts
	t_proofs() {
		const P = this.d.proofs;
		this.$b.html(P.length ? `<div class="fph-banner">${fphI("shield")}${__("Match each receipt with your bank or wallet statement before approving. Approving books the payment against the invoice.")}</div>
			<div class="fph-proofs">${P.map((p) => `<div class="fph-proof" data-p="${p.name}">
				<div class="img" data-view="${fphEsc(p.proof_file || "")}">${p.proof_file ? (/\.pdf$/i.test(p.proof_file) ? `${fphI("receipt")} PDF` : `<img src="${fphEsc(p.proof_file)}">`) : `<span>${__("No picture — TID only")}</span>`}</div>
				<div class="row2"><span class="amt">${fphMoney(p.amount)}</span><span class="grow"></span><span class="fph-pill">${fphEsc(p.method || p.channel)}</span></div>
				<div class="kv"><span>${__("From")}</span><b>${fphEsc(p.payer_name || p.party_name || "—")}</b><span>${__("TID")}</span><b>${fphEsc(p.proof_reference || "—")}</b>
					<span>${__("For")}</span><b>${fphEsc(p.reference_name || "—")}</b><span>${__("Sent")}</span><b>${moment(p.creation).fromNow()}</b></div>
				<div class="row2"><button class="fph-btn ok grow" data-ok="${p.name}">${fphI("check")}${__("Approve")}</button><button class="fph-btn bad" data-no="${p.name}">${fphI("x")}${__("Reject")}</button></div></div>`).join("")}</div>`
			: `<div class="fph-card">${this.empty("check", __("All caught up"), __("Receipts customers upload for UPaisa, Raast and bank transfers appear here."))}</div>`);
		this.$b.find("[data-view]").on("click", (e) => { const u = e.currentTarget.dataset.view; if (u) window.open(u, "_blank"); });
		this.$b.find("[data-ok]").on("click", (e) => frappe.confirm(__("Approve this payment and book it?"), () => fphApi("verify_proof", { txn: e.currentTarget.dataset.ok, approve: 1 }).then(() => { frappe.show_alert({ message: __("Approved"), indicator: "green" }); this.load(); })));
		this.$b.find("[data-no]").on("click", (e) => frappe.prompt({ fieldname: "r", fieldtype: "Small Text", label: __("Reason (the customer sees this)"), reqd: 1, default: __("We could not find this payment in our account.") },
			(v) => fphApi("verify_proof", { txn: e.currentTarget.dataset.no, approve: 0, reason: v.r }).then(() => this.load()), __("Reject receipt")));
	}

	// --------------------------------------------------------------- links
	t_links() {
		const L = this.d.links;
		this.$b.html(`<div class="fph-card"><h4><span class="ic">${fphI("link")}</span>${__("Open payment links")}<span class="rt"><a class="fph-btn sm" href="/app/pay-link">${__("All links")}</a></span></h4>
			${L.length ? `<div class="fph-tablewrap"><table class="fph-table"><thead><tr><th>${__("Customer")}</th><th>${__("For")}</th><th class="num">${__("Amount")}</th><th class="num hm">${__("Paid")}</th><th>${__("Status")}</th><th class="hm">${__("Expires")}</th><th class="hm">${__("Opened")}</th><th></th></tr></thead><tbody>
			${L.map((l) => `<tr><td>${fphEsc(l.party_name || "—")}</td><td>${fphEsc(l.reference_name || l.name)}</td><td class="num"><b>${fphMoney(l.amount)}</b></td><td class="num hm">${fphMoney(l.paid_amount)}</td><td><span class="fph-pill ${fphCls(l.status)}">${__(l.status)}</span></td>
				<td class="hm">${l.expires_on ? moment(l.expires_on).fromNow() : "—"}</td><td class="hm">${l.views || 0}×</td>
				<td class="num"><button class="fph-btn sm" data-copy="${fphEsc(l.pay_url)}" title="${__("Copy link")}">${fphI("copy")}</button><button class="fph-btn sm" data-wa="${l.name}" title="WhatsApp">${fphI("wa")}</button><a class="fph-btn sm" href="/app/pay-link/${l.name}">${fphI("out")}</a></td></tr>`).join("")}</tbody></table></div>`
				: this.empty("link", __("No open links"), __("Use 'Request payment' on an invoice, or create a quick link."))}</div>`);
		this.$b.find("[data-copy]").on("click", (e) => frappe.utils.copy_to_clipboard(e.currentTarget.dataset.copy));
		this.$b.find("[data-wa]").on("click", (e) => fphApi("send_link", { name: e.currentTarget.dataset.wa, via: "WhatsApp" }).then((r) => window.open(r.whatsapp, "_blank")));
	}

	new_link() {
		const d = new frappe.ui.Dialog({ title: __("New payment link"), fields: [
			{ fieldname: "amount", fieldtype: "Currency", label: __("Amount (Rs)"), reqd: 1 },
			{ fieldname: "customer", fieldtype: "Link", options: "Customer", label: __("Customer (optional)") },
			{ fieldname: "party_name", fieldtype: "Data", label: __("Name to show"), depends_on: "eval:!doc.customer" },
			{ fieldname: "description", fieldtype: "Data", label: __("What is it for?"), reqd: 1 },
			{ fieldtype: "Column Break" },
			{ fieldname: "contact_mobile", fieldtype: "Data", label: __("Customer mobile") },
			{ fieldname: "contact_email", fieldtype: "Data", options: "Email", label: __("Customer email") },
			{ fieldname: "allow_partial", fieldtype: "Check", label: __("Allow part payment") }],
			primary_action_label: __("Create link"), primary_action: (v) => fphApi("quick_link", v).then((l) => { d.hide(); fibersoft_pay_share(l); this.load(); }) });
		d.show();
	}

	// --------------------------------------------------------------- payouts
	t_payouts() {
		const B = this.d.batches;
		this.$b.html(`${!this.d.manager ? `<div class="fph-banner warn">${fphI("shield")}${__("Only a Payments Manager can create or approve payouts.")}</div>` : ""}
			<div class="fph-card"><h4><span class="ic">${fphI("send")}</span>${__("Payout batches")}<span class="rt">${this.d.manager ? `<button class="fph-btn pri sm" data-new>${fphI("plus")}${__("New payout")}</button>` : ""}<a class="fph-btn sm" href="/app/pay-beneficiary">${fphI("users")}${__("Beneficiaries")}</a></span></h4>
			${B.length ? `<div class="fph-tablewrap"><table class="fph-table"><thead><tr><th>${__("Batch")}</th><th>${__("Title")}</th><th class="num">${__("Amount")}</th><th class="num hm">${__("Paid")}</th><th>${__("Status")}</th><th class="hm">${__("Created by")}</th><th></th></tr></thead><tbody>
			${B.map((b) => `<tr><td><a href="#" data-open="${b.name}">${b.name}</a></td><td>${fphEsc(b.title)}</td><td class="num"><b>${fphMoney(b.total_amount)}</b></td><td class="num hm">${b.paid_count}/${b.item_count}</td>
				<td><span class="fph-pill ${fphCls(b.status)}">${__(b.status)}</span></td><td class="hm">${fphEsc(frappe.user.full_name(b.submitted_by || ""))}</td><td class="num"><button class="fph-btn sm" data-open="${b.name}">${__("Open")}</button></td></tr>`).join("")}</tbody></table></div>`
				: this.empty("send", __("No payouts yet"), __("Pay suppliers, salaries and expense claims to JazzCash, Easypaisa, UPaisa or bank accounts."))}</div>`);
		this.$b.find("[data-new]").on("click", () => this.new_payout());
		this.$b.find("[data-open]").on("click", (e) => { e.preventDefault(); this.open_batch(e.currentTarget.dataset.open); });
	}

	new_payout() {
		const d = new frappe.ui.Dialog({ title: __("New payout"), size: "extra-large", fields: [
			{ fieldname: "source", fieldtype: "Select", label: __("What do you want to pay?"), options: [{ value: "Purchase Invoice", label: __("Supplier invoices due") }, { value: "Expense Claim", label: __("Approved expense claims") }, { value: "Salary Slip", label: __("Salaries (salary slips)") }], default: "Purchase Invoice" },
			{ fieldtype: "Column Break" }, { fieldname: "upto", fieldtype: "Date", label: __("Due up to"), default: frappe.datetime.get_today() },
			{ fieldtype: "Column Break" }, { fieldname: "title", fieldtype: "Data", label: __("Batch title") },
			{ fieldtype: "Section Break" }, { fieldname: "h", fieldtype: "HTML" }],
			primary_action_label: __("Create batch"), primary_action: () => {
				const rows = (this._cand || []).filter((r, i) => d.$wrapper.find(`[data-ci="${i}"]`).prop("checked"));
				if (!rows.length) return frappe.msgprint(__("Tick at least one payment"));
				fphApi("create_batch", { rows: JSON.stringify(rows), title: d.get_value("title") }).then((n) => { d.hide(); this.tab = "payouts"; this.load().then(() => this.open_batch(n)); });
			} });
		const load = () => {
			const $h = d.fields_dict.h.$wrapper.html(`<div class="mu">${__("Loading…")}</div>`);
			fphApi("payout_candidates", { source: d.get_value("source"), upto: d.get_value("upto") }).then((rows) => {
				this._cand = rows;
				if (!rows.length) return $h.html(`<div class="fph">${this.empty("check", __("Nothing to pay"), __("No unpaid items found for this selection."))}</div>`);
				const total = rows.reduce((s, r) => s + (r.in_batch ? 0 : +r.amount), 0);
				$h.html(`<div class="fph"><div class="fph-tablewrap"><table class="fph-table"><thead><tr><th><input type="checkbox" data-all checked></th><th>${__("Pay to")}</th><th>${__("For")}</th><th>${__("Due")}</th><th>${__("Wallet / account")}</th><th class="num">${__("Amount")}</th></tr></thead><tbody>
					${rows.map((r, i) => `<tr><td><input type="checkbox" data-ci="${i}" ${r.in_batch ? "disabled" : "checked"}></td><td><b>${fphEsc(r.name_ || r.party)}</b><div class="mu">${fphEsc(r.party_type)}</div></td><td>${fphEsc(r.reference_name)}${r.in_batch ? ` <span class="fph-pill Pending">${__("already in a batch")}</span>` : ""}</td><td>${r.due ? moment(r.due).format("D MMM") : ""}</td>
						<td>${r.account_no ? `${fphEsc(r.method)} · <b>${fphEsc(r.account_no)}</b>` : `<a href="#" data-ben="${i}" style="color:#b45309">${fphI("plus")} ${__("Add wallet / account")}</a>`}</td><td class="num"><b>${fphMoney(r.amount)}</b></td></tr>`).join("")}</tbody></table></div>
					<div class="row2" style="justify-content:flex-end;margin-top:8px"><span class="mu">${__("Selected total")}:</span><b data-tot>${fphMoney(total)}</b></div></div>`);
				const recalc = () => $h.find("[data-tot]").text(fphMoney(rows.reduce((s, r, i) => s + ($h.find(`[data-ci="${i}"]`).prop("checked") ? +r.amount : 0), 0)));
				$h.find("[data-ci]").on("change", recalc);
				$h.find("[data-all]").on("change", (e) => { $h.find("[data-ci]:not(:disabled)").prop("checked", e.target.checked); recalc(); });
				$h.find("[data-ben]").on("click", (e) => { e.preventDefault(); const r = rows[+e.currentTarget.dataset.ben]; fibersoft_pay_beneficiary(r.party_type, r.party, r.name_, load); });
			});
		};
		d.fields_dict.source.$input.on("change", load);
		d.fields_dict.upto.$input.on("change", load);
		d.show();
		load();
	}

	open_batch(name) {
		frappe.db.get_doc("Payout Batch", name).then((b) => {
			const mgr = this.d.manager, me = frappe.session.user;
			const acts = [];
			if (["Draft", "Rejected"].includes(b.status)) acts.push(["submit", __("Send for approval"), "pri"]);
			if (b.status === "Pending Approval" && mgr) acts.push(["approve", __("Approve"), "ok"], ["reject", __("Reject"), "bad"]);
			if (["Approved", "Processing", "Partly Completed"].includes(b.status)) {
				if (b.channel) acts.push(["send", __("Send through {0}", [b.channel]), "pri"]);
				acts.push(["file", __("Download bulk file"), ""], ["import", __("Upload result file"), ""]);
			}
			if (!["Completed", "Partly Completed", "Processing", "Cancelled"].includes(b.status)) acts.push(["cancel", __("Cancel batch"), "bad"]);
			const d = new frappe.ui.Dialog({ title: `${b.name} · ${fphEsc(b.title || "")}`, size: "extra-large", fields: [{ fieldtype: "HTML", fieldname: "h" }] });
			const canMark = ["Approved", "Processing", "Partly Completed"].includes(b.status);
			d.fields_dict.h.$wrapper.html(`<div class="fph">
				<div class="fph-steps">${["Draft", "Pending Approval", "Approved", "Processing", "Completed"].map((s) => `<span class="${s === b.status || (s === "Completed" && b.status === "Partly Completed") ? "on" : ""}">${__(s)}</span>`).join("")}</div>
				${b.status === "Pending Approval" && b.submitted_by === me && me !== "Administrator" ? `<div class="fph-banner warn">${fphI("shield")}${__("You created this batch — another manager must approve it.")}</div>` : ""}
				<div class="row2" style="margin-bottom:10px"><b style="font-size:16px">${fphMoney(b.total_amount)}</b><span class="mu">${__("{0} payments", [b.item_count])} · ${__("paid {0}", [fphMoney(b.paid_amount)])}</span><span class="grow"></span><span class="fph-pill ${fphCls(b.status)}">${__(b.status)}</span></div>
				<div class="fph-tablewrap"><table class="fph-table"><thead><tr><th>#</th><th>${__("Pay to")}</th><th>${__("Method")}</th><th>${__("Wallet / account")}</th><th>${__("For")}</th><th class="num">${__("Amount")}</th><th>${__("Status")}</th><th></th></tr></thead><tbody>
				${b.items.map((i) => `<tr><td>${i.idx}</td><td><b>${fphEsc(i.beneficiary_name || i.party)}</b></td><td>${fphEsc(i.method || "—")}</td><td>${fphEsc(i.account_no || "—")}</td><td>${fphEsc(i.reference_name || "")}</td><td class="num"><b>${fphMoney(i.amount)}</b></td>
					<td><span class="fph-pill ${fphCls(i.status)}" title="${fphEsc(i.error || "")}">${__(i.status)}</span>${i.provider_ref ? `<div class="mu">${fphEsc(i.provider_ref)}</div>` : ""}</td>
					<td class="num">${canMark && i.status === "Pending" ? `<button class="fph-btn sm" data-mark="${i.name}">${__("Mark paid")}</button>` : i.payment_entry ? `<span class="mu">${fphEsc(i.payment_entry)}</span>` : ""}</td></tr>`).join("")}</tbody></table></div>
				<div class="row2" style="justify-content:flex-end;margin-top:12px">${acts.map(([a, l, c]) => `<button class="fph-btn ${c}" data-a="${a}">${l}</button>`).join("")}<a class="fph-btn" href="/app/payout-batch/${b.name}">${__("Edit / details")}</a></div></div>`);
			const done = (msg) => { if (msg) frappe.show_alert({ message: msg, indicator: "green" }); d.hide(); this.load().then(() => this.open_batch(name)); };
			const act = (a, extra) => fphApi("batch_action", { name, action: a, ...(extra || {}) }).then((s) => done(__(s)));
			d.$wrapper.find("[data-a]").on("click", (e) => {
				const a = e.currentTarget.dataset.a;
				if (a === "reject") return frappe.prompt({ fieldname: "r", fieldtype: "Small Text", label: __("Why?"), reqd: 1 }, (v) => act("reject", { reason: v.r }));
				if (a === "send") return frappe.confirm(__("Send {0} to {1} people now?", [fphMoney(b.total_amount - b.paid_amount), b.items.filter((i) => i.status === "Pending").length]), () => act("send"));
				if (a === "approve") return frappe.confirm(__("Approve payouts of {0}?", [fphMoney(b.total_amount)]), () => act("approve"));
				if (a === "file") { window.open(`/api/method/fibersoft_pay.api.bulk_file?name=${encodeURIComponent(name)}`); setTimeout(() => this.load(), 1500); return; }
				if (a === "import") return this.import_results(name, done);
				act(a);
			});
			d.$wrapper.find("[data-mark]").on("click", (e) => frappe.prompt({ fieldname: "ref", fieldtype: "Data", label: __("Bank / wallet transaction ID") }, (v) => act("mark_paid", { row: e.currentTarget.dataset.mark, ref: v.ref }), __("Mark as paid")));
			d.show();
		});
	}

	import_results(name, done) {
		const inp = $('<input type="file" accept=".csv,text/csv" style="display:none">').appendTo("body");
		inp.on("change", (e) => {
			const f = e.target.files[0];
			if (!f) return;
			f.text().then((txt) => fphApi("import_results", { name, content: txt }).then((r) => { inp.remove(); done(__("{0} payments marked paid", [r.paid])); }));
		});
		inp.trigger("click");
	}

	// --------------------------------------------------------------- channels
	t_channels() {
		const C = this.d.channels;
		const color = (c) => (FPH_P[c.provider === "Manual" ? c.manual_method : c.provider] || FPH_P[c.provider] || ["#0f766e"])[0];
		this.$b.html(`<div class="fph-banner">${fphI("gear")}${__("Turn on the platforms you have merchant accounts with. Start in Test Mode, click Test, then switch Test Mode off to go live.")}</div>
			<div class="fph-chs">${C.map((c) => `<div class="fph-ch ${c.enabled ? "" : "off"}" style="--pc:${color(c)}"><div class="top">${this.pb(c.provider === "Manual" ? c.manual_method || "Manual" : c.provider, true)}
				<div class="grow"><div class="nm">${fphEsc(c.name)}</div><div class="mu">${fphEsc(c.display_label || c.provider)}${c.test_mode ? ` · <b style="color:#b45309">${__("Test mode")}</b>` : ""}</div></div>
				<span class="fph-pill ${c.enabled ? fphCls(c.status) : ""}">${c.enabled ? __(c.status) : __("Off")}</span></div>
				<div class="nums"><div><b>${fphMoney(c.collected_total)}</b><small>${__("Collected")}</small></div><div><b>${c.transactions_count || 0}</b><small>${__("Payments")}</small></div></div>
				${c.last_error && c.status === "Error" ? `<div class="err">${fphEsc(c.last_error)}</div>` : ""}
				<div class="row2"><a class="fph-btn sm" href="/app/pay-channel/${encodeURIComponent(c.name)}">${fphI("gear")}${__("Set up")}</a>${this.d.manager ? `<button class="fph-btn sm" data-test="${fphEsc(c.name)}">${fphI("check")}${__("Test")}</button>` : ""}</div></div>`).join("")}
			<a class="fph-ch" href="/app/pay-channel/new" style="align-items:center;justify-content:center;border-style:dashed;color:var(--mu);min-height:150px;text-decoration:none">${fphI("plus")}<b>${__("Add channel")}</b></a></div>`);
		this.$b.find("[data-test]").on("click", (e) => { const n = e.currentTarget.dataset.test; frappe.dom.freeze(__("Testing…")); fphApi("test_channel", { name: n }).then((r) => { frappe.show_alert({ message: r.message, indicator: r.ok ? "green" : "red" }, 8); this.load(); }).finally(() => frappe.dom.unfreeze()); });
	}
}
