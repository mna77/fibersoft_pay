"""Common provider interface.

start()   -> Result: begin a payment (push to wallet, redirect to hosted page, voucher or manual)
inquire() -> Result: ask the platform for the real status (used before anything is marked paid)
verify_return(params) -> Result: check a signed browser return / IPN
"""

import frappe
from frappe.utils.password import get_decrypted_password

SUCCESS, PENDING, FAILED = "success", "pending", "failed"


class Result(frappe._dict):
	"""status, message, provider_ref, raw, redirect{url,method,fields}, voucher{token,expiry}, txn_ref"""


class Provider:
	name = ""
	methods = ()  # wallet, card, voucher, manual, payout

	def __init__(self, channel):
		self.ch = channel

	@property
	def test(self):
		return bool(self.ch.test_mode)

	def secret(self, field):
		if self.ch.get("__islocal") or not self.ch.name:
			return self.ch.get(field)
		return get_decrypted_password("Pay Channel", self.ch.name, field, raise_exception=False) or self.ch.get(field)

	def need(self, *fields):
		missing = [self.ch.meta.get_label(f) for f in fields if not (self.secret(f) if self.ch.meta.get_field(f).fieldtype == "Password" else self.ch.get(f))]
		if missing:
			frappe.throw(frappe._("{0}: please fill {1}").format(self.ch.name, ", ".join(missing)))

	# interface ---------------------------------------------------------
	def start(self, txn, ctx):
		raise NotImplementedError

	def inquire(self, txn):
		return Result(status=PENDING, message="Status inquiry is not available for this platform")

	def verify_return(self, params):
		raise NotImplementedError

	def test_connection(self):
		return Result(status=SUCCESS, message="OK")

	def payout(self, item, ctx):
		frappe.throw(frappe._("{0} does not support payouts").format(self.name))
