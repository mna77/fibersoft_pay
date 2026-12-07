import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from fibersoft_pay.engine.common import base_url, new_token


class PayLink(Document):
	def validate(self):
		if flt(self.amount) <= 0:
			frappe.throw(_("Amount must be more than zero"))
		if not self.token:
			self.token = new_token()
		self.pay_url = f"{base_url()}/pay/{self.token}"
		self.outstanding = max(flt(self.amount) - flt(self.paid_amount), 0)
		if not self.currency:
			self.currency = "PKR"
