import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class PayChannel(Document):
	def validate(self):
		if self.provider == "Manual" and self.enabled and not (self.account_no or self.qr_image):
			frappe.throw(_("Add the account / wallet number or a QR image so customers know where to pay."))
		if flt(self.fee_percent) < 0 or flt(self.fee_percent) > 20:
			frappe.throw(_("Fee % looks wrong"))
		if flt(self.max_amount) and flt(self.min_amount) > flt(self.max_amount):
			frappe.throw(_("Minimum is more than maximum"))
		if self.provider == "Payout API":
			self.supports_payout = 1
		if not self.display_label:
			self.display_label = self.manual_method if self.provider == "Manual" and self.manual_method else self.provider
		if self.account_no:
			self.account_no = self.account_no.strip()
		changed = self.get_doc_before_save()
		if changed and any(changed.get(f) != self.get(f) for f in ("merchant_id", "api_username", "public_key", "test_mode", "api_url")):
			self.status = "Not Tested"
