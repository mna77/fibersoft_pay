"""Desk endpoints: Payments Hub, payment links, proof checks, payouts."""

import json

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, nowdate

from fibersoft_pay.engine import checkout, links, payouts
from fibersoft_pay.engine.common import brand, settings
from fibersoft_pay.providers import get_provider

ROLES = ("Payments Manager", "Payments User", "System Manager", "Accounts User", "Accounts Manager", "Sales User")


def _guard(manager=False):
	roles = set(frappe.get_roles())
	if frappe.session.user == "Guest" or not (roles & set(ROLES)):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	if manager and not payouts.is_manager():
		frappe.throw(_("Only a Payments Manager can do this."), frappe.PermissionError)


def _j(v, d=None):
	if v in (None, ""):
		return d
	return json.loads(v) if isinstance(v, str) else v


# ------------------------------------------------------------------ links
@frappe.whitelist()
def request_payment(reference_doctype, reference_name, amount=None, allow_partial=0, channels=None, contact_mobile=None, contact_email=None, expires_in_days=None):
	_guard()
	link = links.create_link(reference_doctype, reference_name, amount=flt(amount) if amount not in (None, "") else None, allow_partial=allow_partial,
		channels=_j(channels), contact_mobile=contact_mobile, contact_email=contact_email, expires_in_days=expires_in_days)
	return link_summary(link.name)


@frappe.whitelist()
def quick_link(amount, party_name=None, description=None, contact_mobile=None, contact_email=None, customer=None, allow_partial=0):
	_guard()
	link = links.create_link(amount=flt(amount), party_type="Customer" if customer else None, party=customer, party_name=party_name or customer,
		description=description, contact_mobile=contact_mobile, contact_email=contact_email, allow_partial=allow_partial,
		company=frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default("company"))
	return link_summary(link.name)


@frappe.whitelist()
def link_summary(name):
	_guard()
	l = frappe.get_doc("Pay Link", name)
	return {"name": l.name, "status": l.status, "amount": l.amount, "paid": l.paid_amount, "currency": l.currency, "url": l.pay_url, "party_name": l.party_name,
		"mobile": l.contact_mobile, "email": l.contact_email, "expires_on": str(l.expires_on), "whatsapp": links.whatsapp_url(l), "message": links.message_for(l),
		"reference": l.reference_name, "views": l.views, "qr": qr_svg(l.pay_url)}


def qr_svg(text):
	try:
		import io

		import pyqrcode

		buf = io.BytesIO()
		pyqrcode.create(text, error="M").svg(buf, scale=1, quiet_zone=2, omithw=True, xmldecl=False, svgns=True)
		return buf.getvalue().decode()
	except Exception:
		return ""


@frappe.whitelist()
def links_for(reference_doctype, reference_name):
	_guard()
	rows = frappe.get_all("Pay Link", filters={"reference_doctype": reference_doctype, "reference_name": reference_name},
		fields=["name", "status", "amount", "paid_amount", "pay_url", "expires_on", "views"], order_by="creation desc")
	for r in rows:
		r.txns = frappe.get_all("Pay Transaction", filters={"pay_link": r.name}, fields=["name", "status", "amount", "provider", "method", "provider_ref", "creation"], order_by="creation desc")
	return rows


@frappe.whitelist()
def send_link(name, via="Email", email=None, mobile=None):
	_guard()
	link = frappe.get_doc("Pay Link", name)
	if via == "Email":
		links.send_email(link, email)
		return {"ok": True}
	links.mark_sent(link, via)
	return {"ok": True, "whatsapp": links.whatsapp_url(link, mobile)}


@frappe.whitelist()
def cancel_link(name):
	_guard()
	if frappe.db.get_value("Pay Link", name, "status") in ("Paid",):
		frappe.throw(_("This link is already paid."))
	frappe.db.set_value("Pay Link", name, "status", "Cancelled")
	return True


# ------------------------------------------------------------------ transactions
@frappe.whitelist()
def verify_proof(txn, approve=1, reason=None):
	_guard()
	return checkout.verify_proof(txn, cint(approve), reason)


@frappe.whitelist()
def check_txn(txn):
	_guard()
	checkout.check(txn)
	return checkout.view(frappe.get_doc("Pay Transaction", txn))


@frappe.whitelist()
def test_channel(name):
	_guard(manager=True)
	ch = frappe.get_doc("Pay Channel", name)
	try:
		res = get_provider(ch).test_connection()
	except Exception as e:
		res = frappe._dict(status="failed", message=frappe.utils.strip_html(str(e)))
	ok = res.status == "success"
	frappe.db.set_value("Pay Channel", name, {"status": "Connected" if ok else "Error", "last_error": None if ok else (res.message or "")[:500], "last_checked": now_datetime()})
	return {"ok": ok, "message": res.message}


# ------------------------------------------------------------------ hub
@frappe.whitelist()
def hub(days=30):
	_guard()
	days = cint(days) or 30
	start = add_days(getdate(), -days + 1)
	today = getdate()
	tx = frappe.db.sql("""select t.name, t.status, t.amount, t.fee, t.provider, t.method, t.channel, t.creation, t.completed_on, t.provider_ref, t.payer_mobile,
		t.proof_reference, t.proof_file, t.message, l.party_name, l.reference_doctype, l.reference_name, l.name link
		from `tabPay Transaction` t left join `tabPay Link` l on l.name = t.pay_link where t.creation >= %s order by t.creation desc""", start, as_dict=True)
	ok = [t for t in tx if t.status == "Success"]
	tried = [t for t in tx if t.status in ("Success", "Failed")]
	k = {
		"collected": sum(flt(t.amount) for t in ok), "count": len(ok), "fees": sum(flt(t.fee) for t in ok),
		"today": sum(flt(t.amount) for t in ok if getdate(t.completed_on or t.creation) == today),
		"success_rate": round(100 * len(ok) / max(len(tried), 1), 1),
		"avg": round(sum(flt(t.amount) for t in ok) / max(len(ok), 1), 0),
		"pending_proofs": frappe.db.count("Pay Transaction", {"status": "Awaiting Verification"}),
		"open_links": frappe.db.count("Pay Link", {"status": ["in", ["Sent", "Partly Paid", "Draft"]]}),
		"open_amount": flt(frappe.db.sql("select coalesce(sum(amount - coalesce(paid_amount,0)),0) from `tabPay Link` where status in ('Sent','Partly Paid','Draft')")[0][0]),
		"payouts_waiting": frappe.db.count("Payout Batch", {"status": "Pending Approval"}),
		"payouts_amount": flt(frappe.db.sql("select coalesce(sum(total_amount),0) from `tabPayout Batch` where status in ('Pending Approval','Approved','Processing')")[0][0]),
	}
	by = {}
	for t in ok:
		b = by.setdefault(t.provider, {"provider": t.provider, "amount": 0, "count": 0})
		b["amount"] += flt(t.amount)
		b["count"] += 1
	trend = {}
	for i in range(days):
		d = str(add_days(start, i))
		trend[d] = {"date": d, "amount": 0, "count": 0}
	for t in ok:
		d = str(getdate(t.completed_on or t.creation))
		if d in trend:
			trend[d]["amount"] += flt(t.amount)
			trend[d]["count"] += 1
	channels = frappe.get_all("Pay Channel", fields=["name", "provider", "enabled", "test_mode", "status", "display_label", "collected_total", "transactions_count", "last_error", "manual_method", "supports_payout"],
		order_by="sort_order asc")
	proofs = frappe.db.sql("""select t.name, t.amount, t.channel, t.method, t.proof_reference, t.proof_file, t.payer_name, t.payer_mobile, t.creation, l.party_name, l.reference_name, l.reference_doctype
		from `tabPay Transaction` t left join `tabPay Link` l on l.name=t.pay_link where t.status='Awaiting Verification' order by t.creation asc limit 50""", as_dict=True)
	batches = frappe.get_all("Payout Batch", filters={"status": ["not in", ["Cancelled"]]}, fields=["name", "title", "status", "total_amount", "item_count", "paid_count", "submitted_by", "modified"],
		order_by="modified desc", limit=12)
	open_links = frappe.get_all("Pay Link", filters={"status": ["in", ["Sent", "Partly Paid", "Draft"]]}, fields=["name", "status", "party_name", "reference_name", "amount", "paid_amount", "expires_on", "views", "pay_url", "contact_mobile"],
		order_by="creation desc", limit=12)
	return {"kpi": k, "providers": sorted(by.values(), key=lambda x: -x["amount"]), "trend": list(trend.values()), "transactions": tx[:40], "channels": channels,
		"proofs": proofs, "batches": batches, "links": open_links, "manager": payouts.is_manager(), "brand": brand(), "days": days}


# ------------------------------------------------------------------ payouts
@frappe.whitelist()
def payout_candidates(source, company=None, upto=None):
	_guard()
	return payouts.candidates(source, company or frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default("company"), upto)


@frappe.whitelist()
def create_batch(rows, title=None, company=None, channel=None, paid_from_account=None):
	_guard()
	rows = _j(rows, [])
	if not rows:
		frappe.throw(_("Choose at least one payment"))
	b = frappe.new_doc("Payout Batch")
	b.update({"title": title or _("Payouts {0}").format(frappe.format(nowdate(), {"fieldtype": "Date"})), "company": company or frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default("company"),
		"channel": channel, "paid_from_account": paid_from_account, "posting_date": nowdate()})
	payouts.add_items(b, rows)
	b.insert()
	return b.name


@frappe.whitelist()
def batch_action(name, action, reason=None, row=None, ref=None):
	_guard()
	b = frappe.get_doc("Payout Batch", name)
	b.check_permission("write")
	if action == "submit":
		return payouts.submit_for_approval(b)
	if action == "approve":
		return payouts.approve(b, True)
	if action == "reject":
		return payouts.approve(b, False, reason)
	if action == "send":
		return payouts.execute_api(b)
	if action == "mark_paid":
		payouts.mark_paid(b, row, ref)
		return frappe.db.get_value("Payout Batch", name, "status")
	if action == "cancel":
		if b.status in ("Completed", "Partly Completed", "Processing"):
			frappe.throw(_("Payments already went out from this batch."))
		b.db_set("status", "Cancelled")
		return "Cancelled"
	frappe.throw(_("Unknown action"))


@frappe.whitelist()
def bulk_file(name):
	_guard()
	frappe.get_doc("Payout Batch", name).check_permission("read")
	content = payouts.bulk_file(name)
	frappe.local.response.filename = f"{name}.csv"
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"


@frappe.whitelist(methods=["POST"])
def import_results(name, content):
	_guard()
	frappe.get_doc("Payout Batch", name).check_permission("write")
	return {"paid": payouts.import_results(name, content), "status": frappe.db.get_value("Payout Batch", name, "status")}


def boot(bootinfo):
	try:
		s = frappe.get_cached_doc("Pay Settings")
		bootinfo.fibersoft_pay = {"doctypes": ["Sales Invoice", "Sales Order", "Quotation", "POS Invoice"], "channels": frappe.db.count("Pay Channel", {"enabled": 1})}
	except Exception:
		bootinfo.fibersoft_pay = {"doctypes": [], "channels": 0}
