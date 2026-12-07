"""Payment links: create from any document, send by email / WhatsApp, expire and remind."""

from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, cint, flt, fmt_money, get_datetime, now_datetime

from fibersoft_pay.engine.common import base_url, brand, new_token, settings

PARTY_FIELDS = (("customer", "Customer", "customer_name"), ("party_name", None, "customer_name"), ("supplier", "Supplier", "supplier_name"), ("employee", "Employee", "employee_name"))


def amount_due(doc):
	if doc.meta.get_field("outstanding_amount") and doc.docstatus == 1:
		return flt(doc.outstanding_amount)
	total = flt(doc.get("rounded_total") or doc.get("grand_total") or doc.get("total") or doc.get("amount"))
	return max(total - flt(doc.get("advance_paid")), 0)


def party_of(doc):
	for f, ptype, nf in PARTY_FIELDS:
		if doc.meta.get_field(f) and doc.get(f):
			pt = ptype or (doc.get("quotation_to") if doc.meta.get_field("quotation_to") else "Customer")
			return pt, doc.get(f), doc.get(nf) or doc.get("title") or doc.get(f)
	return None, None, doc.get("title") or doc.name


def contact_of(doc, party_type, party):
	mobile = doc.get("contact_mobile") or doc.get("contact_phone") or doc.get("mobile_no")
	email = doc.get("contact_email") or doc.get("email_id")
	if party and party_type and (not mobile or not email) and frappe.db.exists("DocType", party_type):
		meta = frappe.get_meta(party_type)
		vals = frappe.db.get_value(party_type, party, [f for f in ("mobile_no", "email_id") if meta.get_field(f)] or ["name"], as_dict=True) or {}
		mobile = mobile or vals.get("mobile_no")
		email = email or vals.get("email_id")
	return mobile, email


def create_link(reference_doctype=None, reference_name=None, amount=None, allow_partial=0, channels=None, description=None, contact_mobile=None,
		contact_email=None, expires_in_days=None, party_type=None, party=None, party_name=None, currency=None, company=None):
	doc = frappe.get_doc(reference_doctype, reference_name) if reference_doctype and reference_name else None
	if doc:
		doc.check_permission("read")
		if doc.docstatus == 2:
			frappe.throw(_("Cannot request payment for a cancelled document"))
		open_link = frappe.db.get_value("Pay Link", {"reference_doctype": reference_doctype, "reference_name": reference_name, "status": ["in", ["Draft", "Sent", "Partly Paid"]]})
		if open_link and amount is None:
			return frappe.get_doc("Pay Link", open_link)
		pt, p, pn = party_of(doc)
		party_type, party, party_name = party_type or pt, party or p, party_name or pn
		m, e = contact_of(doc, party_type, party)
		contact_mobile, contact_email = contact_mobile or m, contact_email or e
		currency = currency or doc.get("currency")
		company = company or doc.get("company")
		due = amount_due(doc)
		amount = flt(amount) if amount not in (None, "") else due
		if amount <= 0:
			frappe.throw(_("Nothing to pay on {0}").format(reference_name))
		if due and amount > due + 0.01 and doc.meta.get_field("outstanding_amount"):
			frappe.throw(_("Amount is more than the outstanding {0}").format(fmt_money(due, currency=currency)))
	if flt(amount) <= 0:
		frappe.throw(_("Enter an amount"))
	days = cint(expires_in_days) or cint(settings().link_expiry_days) or 7
	link = frappe.get_doc({
		"doctype": "Pay Link", "reference_doctype": reference_doctype, "reference_name": reference_name, "company": company,
		"party_type": party_type if party_type in ("Customer", "Supplier", "Employee", "Lead") else None, "party": party if party_type in ("Customer", "Supplier", "Employee", "Lead") else None,
		"party_name": party_name, "contact_mobile": contact_mobile, "contact_email": contact_email, "currency": currency or "PKR", "amount": flt(amount),
		"allow_partial": cint(allow_partial), "channels": "\n".join(channels) if isinstance(channels, (list, tuple)) else channels,
		"description": description or (f"{_(reference_doctype)} {reference_name}" if reference_name else _("Payment")),
		"expires_on": add_days(now_datetime(), days), "token": new_token(), "status": "Draft",
	})
	link.pay_url = f"{base_url()}/pay/{link.token}"
	link.insert(ignore_permissions=True)
	return link


def message_for(link):
	s = settings()
	tpl = s.whatsapp_template or "Dear {party_name}, please pay {currency} {amount} for {reference_name}: {pay_url}"
	return tpl.format(party_name=link.party_name or _("Customer"), currency=link.currency or "PKR", amount=fmt_money(link.outstanding or link.amount, precision=0),
		reference_name=link.reference_name or link.description or "", pay_url=link.pay_url, brand=brand().name)


def whatsapp_url(link, mobile=None):
	m = "".join(c for c in str(mobile or link.contact_mobile or "") if c.isdigit())
	if m.startswith("0") and len(m) == 11:
		m = "92" + m[1:]
	return f"https://wa.me/{m}?text={quote(message_for(link))}" if m else f"https://wa.me/?text={quote(message_for(link))}"


def send_email(link, email=None):
	email = email or link.contact_email
	if not email:
		frappe.throw(_("No email address for this customer"))
	b = brand()
	amt = fmt_money(link.outstanding or link.amount, currency=link.currency)
	frappe.sendmail(recipients=[email], subject=_("Payment request {0} from {1}").format(link.reference_name or link.name, b.name),
		message=f"""<div style="font-family:Arial,sans-serif;max-width:520px;margin:auto;border:1px solid #e5e7eb;border-radius:12px;padding:24px">
			<h2 style="margin:0 0 6px;color:{b.color}">{frappe.utils.escape_html(b.name)}</h2>
			<p>{_("Dear {0},").format(frappe.utils.escape_html(link.party_name or _("Customer")))}</p>
			<p>{_("Please pay")} <b>{amt}</b> {_("for")} <b>{frappe.utils.escape_html(link.description or "")}</b>.</p>
			<p style="text-align:center;margin:24px 0"><a href="{link.pay_url}" style="background:{b.color};color:#fff;padding:12px 26px;border-radius:8px;text-decoration:none;font-weight:bold">{_("Pay now")}</a></p>
			<p style="color:#6b7280;font-size:13px">{_("You can pay with JazzCash, Easypaisa, card, Raast or bank transfer.")}<br>{_("This link expires on {0}.").format(frappe.format(link.expires_on, {"fieldtype": "Datetime"}))}</p></div>""",
		reference_doctype="Pay Link", reference_name=link.name, now=frappe.flags.in_test)
	mark_sent(link, "Email")


def mark_sent(link, via):
	vals = {"sent_via": via if not link.sent_via or via in (link.sent_via or "") else f"{link.sent_via}, {via}", "sent_on": now_datetime()}
	if link.status == "Draft":
		vals["status"] = "Sent"
	frappe.db.set_value("Pay Link", link.name, vals)


def refresh_status(link_name):
	link = frappe.get_doc("Pay Link", link_name)
	paid = frappe.db.sql("select coalesce(sum(amount),0) from `tabPay Transaction` where pay_link=%s and status='Success'", link_name)[0][0]
	paid = flt(paid)
	status = link.status
	if paid >= flt(link.amount) - 0.01:
		status = "Paid"
	elif paid > 0:
		status = "Partly Paid"
	frappe.db.set_value("Pay Link", link_name, {"paid_amount": paid, "outstanding": max(flt(link.amount) - paid, 0), "status": status})
	return status


def expire_links():
	for name in frappe.get_all("Pay Link", filters={"status": ["in", ["Draft", "Sent"]], "expires_on": ["<", now_datetime()]}, pluck="name"):
		frappe.db.set_value("Pay Link", name, "status", "Expired")


def send_reminders():
	days = cint(settings().reminder_days)
	if not days:
		return
	soon = add_days(now_datetime(), days)
	for l in frappe.get_all("Pay Link", filters={"status": ["in", ["Sent", "Partly Paid"]], "expires_on": ["between", [now_datetime(), soon]], "reminders_sent": 0,
			"contact_email": ["is", "set"]}, fields=["name"]):
		try:
			link = frappe.get_doc("Pay Link", l.name)
			send_email(link)
			frappe.db.set_value("Pay Link", l.name, "reminders_sent", cint(link.reminders_sent) + 1)
		except Exception:
			frappe.log_error(title=f"Pay reminder {l.name}")


def on_submit_auto(doc, method=None):
	"""doc_events hook: create (and optionally email) a link when a configured document is submitted."""
	s = settings()
	dts = [x.strip() for x in (s.auto_doctypes or "").splitlines() if x.strip()]
	if doc.doctype not in dts or amount_due(doc) <= 0:
		return
	try:
		link = create_link(doc.doctype, doc.name)
		if s.auto_send == "Email" and link.contact_email:
			send_email(link)
	except Exception:
		frappe.log_error(title=f"Auto pay link {doc.doctype} {doc.name}")
