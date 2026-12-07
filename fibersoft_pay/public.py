"""Endpoints used by customers (no login) and by payment platforms (returns / notifications)."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint

from fibersoft_pay.engine import checkout


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=120, seconds=600)
def info(token):
	return checkout.page_data(token)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=600)
def start(token, channel, method=None, amount=None, mobile=None, cnic=None, email=None):
	return checkout.start(token, channel, method, amount, mobile, cnic, email)


@frappe.whitelist(allow_guest=True)
@rate_limit(limit=400, seconds=600)
def status(token, txn):
	return checkout.poll(token, txn)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=600)
def proof(token, channel, amount=None, reference=None, payer_name=None, mobile=None):
	file_url = None
	f = frappe.request.files.get("file") if frappe.request and frappe.request.files else None
	if f:
		content = f.stream.read()
		if len(content) > 5 * 1024 * 1024:
			frappe.throw(_("Please upload a file smaller than 5 MB"))
		ext = (f.filename or "").rsplit(".", 1)[-1].lower()
		if ext not in ("jpg", "jpeg", "png", "webp", "pdf", "heic"):
			frappe.throw(_("Upload a picture or PDF of the receipt"))
		link = checkout.get_link(token)
		doc = frappe.get_doc({"doctype": "File", "file_name": f"receipt-{link.name}.{ext}", "content": content, "is_private": 1,
			"attached_to_doctype": "Pay Link", "attached_to_name": link.name})
		doc.flags.ignore_permissions = True
		doc.insert()
		file_url = doc.file_url
	return checkout.submit_proof(token, channel, amount, reference, file_url, payer_name, mobile)


def _params():
	p = dict(frappe.form_dict)
	p.pop("cmd", None)
	return p


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def back(txn=None, **kw):
	"""Browser return from JazzCash / PayFast / Safepay hosted pages."""
	params = _params()
	txn = txn or params.pop("txn", None)
	if not txn or not frappe.db.exists("Pay Transaction", txn):
		frappe.local.response.update(type="redirect", location="/")
		return
	try:
		url = checkout.handle_return(txn, params)
	except Exception:
		frappe.log_error(title=f"Pay return {txn}")
		token = frappe.db.get_value("Pay Link", frappe.db.get_value("Pay Transaction", txn, "pay_link"), "token")
		url = f"/pay/{token}?txn={txn}"
	frappe.local.response.update(type="redirect", location=url)


@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])
def notify(txn=None, **kw):
	"""Server-to-server notification (PayFast checkout URL / IPN)."""
	params = _params()
	txn = txn or params.pop("txn", None)
	if txn and frappe.db.exists("Pay Transaction", txn):
		checkout.handle_return(txn, params)
	return "OK"


@frappe.whitelist(allow_guest=True, methods=["POST"])
def safepay_webhook():
	from fibersoft_pay.providers import get_provider

	body = frappe.request.get_data() or b""
	sig = frappe.get_request_header("X-SFPY-SIGNATURE") or ""
	data = frappe.parse_json(body.decode() or "{}")
	payload = (data.get("data") or {}) if isinstance(data, dict) else {}
	tracker = payload.get("tracker") or (payload.get("notification") or {}).get("tracker")
	txn = frappe.db.get_value("Pay Transaction", {"provider_ref": tracker, "provider": "Safepay"}) if tracker else None
	if not txn:
		return "IGNORED"
	ch = frappe.get_doc("Pay Channel", frappe.db.get_value("Pay Transaction", txn, "channel"))
	if not get_provider(ch).verify_webhook(body, sig):
		frappe.local.response.http_status_code = 401
		return "BAD SIGNATURE"
	checkout.check(txn)
	return "OK"
