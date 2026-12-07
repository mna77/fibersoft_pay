"""Customer payment flow: start, poll, verify, finalize. Nothing is marked paid without platform confirmation."""

import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, flt, now_datetime, time_diff_in_seconds

from fibersoft_pay.engine import accounting, links
from fibersoft_pay.engine.common import base_url, brand, new_txn_ref
from fibersoft_pay.providers import get_provider
from fibersoft_pay.providers.base import FAILED, PENDING, SUCCESS

METHOD_LABEL = {"wallet": "Mobile wallet", "card": "Card / bank / Raast", "voucher": "Shop voucher", "manual": "Transfer + receipt"}


def get_link(token):
	name = frappe.db.get_value("Pay Link", {"token": token})
	if not name:
		frappe.throw(_("This payment link is not valid."), frappe.DoesNotExistError)
	return frappe.get_doc("Pay Link", name)


def offered_channels(link):
	filters = {"enabled": 1}
	chans = frappe.get_all("Pay Channel", filters=filters, fields=["name", "provider", "display_label", "company", "min_amount", "max_amount", "manual_method",
		"account_title", "account_no", "bank_name", "qr_image", "instructions", "require_proof", "test_mode", "fee_percent", "fee_fixed"], order_by="sort_order asc, creation asc")
	allowed = [c.strip() for c in (link.channels or "").splitlines() if c.strip()]
	out = []
	for c in chans:
		if c.provider == "Payout API":
			continue
		if allowed and c.name not in allowed:
			continue
		if c.company and link.company and c.company != link.company:
			continue
		out.append(c)
	return out


def page_data(token):
	link = get_link(token)
	if link.status in ("Draft", "Sent", "Partly Paid") and link.expires_on and link.expires_on < now_datetime():
		frappe.db.set_value("Pay Link", link.name, "status", "Expired")
		link.status = "Expired"
	frappe.db.sql("update `tabPay Link` set views = coalesce(views,0) + 1 where name=%s", link.name)
	due = flt(link.outstanding) if link.status == "Partly Paid" else flt(link.amount) - flt(link.paid_amount)
	chans = []
	for c in offered_channels(link):
		p = get_provider(frappe.get_doc("Pay Channel", c.name))
		chans.append({"name": c.name, "provider": c.provider, "label": c.display_label or c.name, "methods": list(p.methods), "test": bool(c.test_mode) and c.provider != "Manual",
			"min": flt(c.min_amount), "max": flt(c.max_amount),
			"manual": {"method": c.manual_method, "title": c.account_title, "account": c.account_no, "bank": c.bank_name, "qr": c.qr_image,
				"instructions": c.instructions, "proof": c.require_proof} if c.provider == "Manual" else None})
	txns = frappe.get_all("Pay Transaction", filters={"pay_link": link.name}, fields=["name", "status", "amount", "provider", "method", "provider_ref", "completed_on", "voucher_token", "message"],
		order_by="creation desc", limit=30)
	b = brand()
	return {
		"brand": {"name": b.name, "logo": b.logo, "color": b.color, "phone": b.phone},
		"link": {"name": link.name, "status": link.status, "party_name": link.party_name, "reference": link.reference_name, "reference_type": _(link.reference_doctype) if link.reference_doctype else "",
			"description": link.description, "currency": link.currency or "PKR", "amount": flt(link.amount), "paid": flt(link.paid_amount), "due": max(due, 0),
			"allow_partial": cint(link.allow_partial), "expires_on": str(link.expires_on or ""), "mobile": link.contact_mobile or "", "email": link.contact_email or ""},
		"channels": chans,
		"transactions": [{"id": t.name, "status": t.status, "amount": t.amount, "provider": t.provider, "method": t.method, "ref": t.provider_ref, "on": str(t.completed_on or ""),
			"voucher": t.voucher_token, "message": t.message} for t in txns],
	}


def fee_for(ch, amount):
	return round(flt(amount) * flt(ch.fee_percent) / 100 + flt(ch.fee_fixed), 2)


def start(token, channel, method=None, amount=None, mobile=None, cnic=None, email=None):
	link = get_link(token)
	if link.status not in ("Draft", "Sent", "Partly Paid"):
		frappe.throw(_("This payment link is {0}.").format(_(link.status)))
	if link.expires_on and link.expires_on < now_datetime():
		frappe.throw(_("This payment link has expired."))
	ch = frappe.get_doc("Pay Channel", channel)
	if channel not in [c.name for c in offered_channels(link)]:
		frappe.throw(_("This payment method is not available."))
	due = max(flt(link.amount) - flt(link.paid_amount), 0)
	amount = flt(amount) if amount and cint(link.allow_partial) else due
	if amount <= 0 or amount > due + 0.01:
		frappe.throw(_("Please enter an amount up to {0}").format(due))
	if flt(ch.min_amount) and amount < flt(ch.min_amount):
		frappe.throw(_("Minimum for {0} is {1}").format(ch.display_label or ch.name, ch.min_amount))
	if flt(ch.max_amount) and amount > flt(ch.max_amount):
		frappe.throw(_("Maximum for {0} is {1}. Please choose another method or pay in parts.").format(ch.display_label or ch.name, ch.max_amount))
	provider = get_provider(ch)
	method = method if method in provider.methods else provider.methods[0]
	# one live attempt at a time per link
	live = frappe.get_all("Pay Transaction", filters={"pay_link": link.name, "status": ["in", ["Initiated", "Pending"]], "creation": [">", add_to_date(now_datetime(), minutes=-3)]}, pluck="name")
	for t in live:
		if method in ("wallet",):
			frappe.throw(_("A payment request was just sent. Please approve it on your phone or wait 3 minutes."))
	txn = frappe.get_doc({"doctype": "Pay Transaction", "pay_link": link.name, "channel": ch.name, "provider": ch.provider, "method": ("Card" if method == "card" and ch.provider in ("JazzCash", "Safepay") else METHOD_LABEL.get(method, method)),
		"amount": amount, "fee": fee_for(ch, amount), "currency": link.currency or "PKR", "payer_mobile": mobile, "txn_ref": new_txn_ref(), "status": "Initiated"})
	txn.insert(ignore_permissions=True)
	frappe.db.commit()
	ctx = frappe._dict(method=method, mobile=mobile, cnic=cnic, email=email or link.contact_email, brand=brand().name,
		return_url=f"{base_url()}/api/method/fibersoft_pay.public.back?txn={txn.name}", cancel_url=f"{base_url()}/pay/{token}",
		notify_url=f"{base_url()}/api/method/fibersoft_pay.public.notify?txn={txn.name}")
	data = frappe._dict(txn.as_dict(), description=link.description, bill_ref=link.reference_name or link.name)
	try:
		res = provider.start(data, ctx)
	except Exception as e:
		frappe.db.rollback()
		res = frappe._dict(status=FAILED, message=str(e) if not isinstance(e, frappe.ValidationError) else frappe.utils.strip_html(str(e)))
		if not getattr(e, "status", None) and not isinstance(e, frappe.ValidationError):
			frappe.log_error(title=f"Pay start {ch.name}")
	return apply(txn.name, res, first=True)


def apply(txn_name, res, first=False, source="platform"):
	"""Write a provider result to the transaction (idempotent)."""
	txn = frappe.get_doc("Pay Transaction", txn_name)
	if txn.status in ("Success", "Refunded", "Rejected"):
		return view(txn)
	vals = {"message": (res.get("message") or "")[:500], "checks": cint(txn.checks) + (0 if first else 1)}
	if res.get("raw") is not None:
		vals["response"] = json.dumps(res.get("raw"), default=str)[:60000]
	if res.get("provider_ref"):
		vals["provider_ref"] = str(res.provider_ref)[:140]
	if res.get("voucher"):
		vals["voucher_token"] = str(res.voucher.get("token") or "")[:140]
	st = res.get("status")
	if st == SUCCESS:
		frappe.db.set_value("Pay Transaction", txn.name, vals)
		return finalize(txn.name)
	if st == FAILED:
		vals["status"] = "Failed"
	elif res.get("manual"):
		vals["status"] = "Pending"
	else:
		vals["status"] = "Pending"
	frappe.db.set_value("Pay Transaction", txn.name, vals)
	frappe.db.commit()
	out = view(frappe.get_doc("Pay Transaction", txn.name))
	if res.get("redirect"):
		out["redirect"] = res.redirect
	if res.get("voucher"):
		out["voucher"] = res.voucher
	if res.get("manual"):
		out["manual"] = True
	return out


def finalize(txn_name):
	txn = frappe.get_doc("Pay Transaction", txn_name)
	if txn.status == "Success":
		return view(txn)
	frappe.db.set_value("Pay Transaction", txn.name, {"status": "Success", "completed_on": now_datetime()})
	frappe.db.sql("update `tabPay Channel` set collected_total = coalesce(collected_total,0) + %s, transactions_count = coalesce(transactions_count,0) + 1 where name=%s",
		(flt(txn.amount), txn.channel))
	links.refresh_status(txn.pay_link)
	frappe.db.commit()
	txn.reload()
	try:
		pe = accounting.payment_entry_for_txn(txn)
		if pe:
			frappe.db.set_value("Pay Transaction", txn.name, "payment_entry", pe)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title=f"Pay: payment entry for {txn.name}")
		frappe.db.set_value("Pay Transaction", txn.name, "message", _("Paid. The accounting entry needs attention (see Error Log)."))
		frappe.db.commit()
	notify_desk(txn.name)
	return view(frappe.get_doc("Pay Transaction", txn.name))


def view(txn):
	return {"id": txn.name, "status": txn.status, "message": txn.message, "amount": flt(txn.amount), "provider": txn.provider, "method": txn.method,
		"ref": txn.provider_ref, "txn_ref": txn.txn_ref, "voucher": {"token": txn.voucher_token} if txn.voucher_token else None, "on": str(txn.completed_on or "")}


def poll(token, txn_id):
	link = get_link(token)
	txn = frappe.get_doc("Pay Transaction", txn_id)
	if txn.pay_link != link.name:
		frappe.throw(_("Not found"), frappe.DoesNotExistError)
	if txn.status in ("Initiated", "Pending") and txn.provider != "Manual":
		last = txn.modified
		if cint(txn.checks) < 60 and time_diff_in_seconds(now_datetime(), last) >= 4:
			check(txn)
			txn.reload()
	return view(txn)


def check(txn):
	"""Ask the platform for the real status."""
	if isinstance(txn, str):
		txn = frappe.get_doc("Pay Transaction", txn)
	try:
		res = get_provider(txn.channel).inquire(frappe._dict(txn.as_dict()))
	except Exception as e:
		frappe.db.set_value("Pay Transaction", txn.name, {"checks": cint(txn.checks) + 1, "message": str(e)[:300]})
		frappe.db.commit()
		return
	if res.status == PENDING:
		frappe.db.set_value("Pay Transaction", txn.name, {"checks": cint(txn.checks) + 1})
		frappe.db.commit()
		return
	return apply(txn.name, res)


def handle_return(txn_id, params):
	"""Browser comes back from a hosted checkout. Verify signature, then confirm with an inquiry when possible."""
	txn = frappe.get_doc("Pay Transaction", txn_id)
	provider = get_provider(txn.channel)
	try:
		res = provider.verify_return(params)
	except NotImplementedError:
		res = frappe._dict(status=PENDING)
	if res.get("txn_ref") and res.txn_ref != txn.txn_ref:
		res = frappe._dict(status=FAILED, message=_("Reference mismatch"))
	if res.status == SUCCESS and txn.provider in ("JazzCash", "Safepay"):
		if res.get("tracker") and not txn.provider_ref:
			frappe.db.set_value("Pay Transaction", txn.name, "provider_ref", res.tracker)
			txn.provider_ref = res.tracker
		confirm = provider.inquire(frappe._dict(txn.as_dict()))
		if confirm.status == FAILED:
			res = confirm
		elif confirm.status == PENDING and txn.provider == "JazzCash":
			res = frappe._dict(status=PENDING, message=_("Payment is being confirmed"), raw=res.raw)
	apply(txn.name, res)
	link_token = frappe.db.get_value("Pay Link", txn.pay_link, "token")
	return f"{base_url()}/pay/{link_token}?txn={txn.name}"


def submit_proof(token, channel, amount, reference, file_url=None, payer_name=None, mobile=None):
	link = get_link(token)
	ch = frappe.get_doc("Pay Channel", channel)
	if ch.provider != "Manual" or channel not in [c.name for c in offered_channels(link)]:
		frappe.throw(_("This payment method is not available."))
	due = max(flt(link.amount) - flt(link.paid_amount), 0)
	amount = flt(amount) if amount and cint(link.allow_partial) else due
	if amount <= 0 or amount > due + 0.01:
		frappe.throw(_("Please enter an amount up to {0}").format(due))
	reference = (reference or "").strip()
	if ch.require_proof and not (file_url or reference):
		frappe.throw(_("Please add the transaction ID or upload a screenshot of the receipt."))
	if reference and frappe.db.exists("Pay Transaction", {"proof_reference": reference, "channel": ch.name, "status": ["in", ["Awaiting Verification", "Success"]]}):
		frappe.throw(_("This transaction ID was already submitted."))
	txn = frappe.get_doc({"doctype": "Pay Transaction", "pay_link": link.name, "channel": ch.name, "provider": "Manual", "method": ch.manual_method or "Transfer",
		"amount": amount, "fee": fee_for(ch, amount), "currency": link.currency or "PKR", "payer_mobile": mobile, "payer_name": payer_name, "txn_ref": new_txn_ref(),
		"status": "Awaiting Verification", "proof_file": file_url, "proof_reference": reference[:140], "message": _("Waiting for the receipt to be checked")})
	txn.insert(ignore_permissions=True)
	notify_desk(txn.name, proof=True)
	return view(txn)


def verify_proof(txn_name, approve=True, reason=None):
	txn = frappe.get_doc("Pay Transaction", txn_name)
	if txn.status != "Awaiting Verification":
		frappe.throw(_("This payment is {0}.").format(_(txn.status)))
	if approve:
		frappe.db.set_value("Pay Transaction", txn.name, {"verified_by": frappe.session.user, "provider_ref": txn.proof_reference or txn.txn_ref})
		return finalize(txn.name)
	frappe.db.set_value("Pay Transaction", txn.name, {"status": "Rejected", "verified_by": frappe.session.user, "rejection_reason": reason or _("Receipt could not be matched"),
		"message": reason or _("Receipt could not be matched")})
	return view(frappe.get_doc("Pay Transaction", txn.name))


def notify_desk(txn_name, proof=False):
	try:
		t = frappe.db.get_value("Pay Transaction", txn_name, ["status", "amount", "provider", "pay_link"], as_dict=True)
		frappe.publish_realtime("fibersoft_pay_update", {"txn": txn_name, "status": t.status, "amount": t.amount, "provider": t.provider, "link": t.pay_link, "proof": proof}, after_commit=True)
	except Exception:
		pass


def check_pending():
	"""Scheduler: confirm pending wallet / voucher / card payments, give up after 2 days."""
	rows = frappe.get_all("Pay Transaction", filters={"status": ["in", ["Initiated", "Pending"]], "provider": ["!=", "Manual"], "creation": [">", add_to_date(now_datetime(), days=-2)]},
		fields=["name", "creation", "provider"], limit=200)
	for r in rows:
		check(r.name)
	old = frappe.get_all("Pay Transaction", filters={"status": ["in", ["Initiated", "Pending"]], "provider": ["!=", "Manual"], "creation": ["<", add_to_date(now_datetime(), days=-2)]}, pluck="name")
	for n in old:
		frappe.db.set_value("Pay Transaction", n, {"status": "Failed", "message": _("No confirmation received from the platform")})
	frappe.db.commit()
