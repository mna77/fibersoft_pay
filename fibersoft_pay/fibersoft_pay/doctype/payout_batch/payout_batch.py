import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

LOCKED = ("Approved", "Processing", "Completed", "Partly Completed", "Cancelled")


class PayoutBatch(Document):
	def validate(self):
		before = self.get_doc_before_save()
		if before and before.status in LOCKED and not self.flags.from_engine:
			old = [(i.party, i.account_no, flt(i.amount)) for i in before.items]
			new = [(i.party, i.account_no, flt(i.amount)) for i in self.items]
			if old != new:
				frappe.throw(_("This batch is approved. Payments can no longer be changed."))
		if before and before.status == "Pending Approval" and self.status == "Pending Approval":
			old = [(i.party, i.account_no, flt(i.amount)) for i in before.items]
			if old != [(i.party, i.account_no, flt(i.amount)) for i in self.items]:
				self.status = "Draft"
		for i in self.items:
			if i.beneficiary and not i.account_no:
				b = frappe.db.get_value("Pay Beneficiary", i.beneficiary, ["beneficiary_name", "method", "account_no"], as_dict=True)
				if b:
					i.beneficiary_name, i.method, i.account_no = i.beneficiary_name or b.beneficiary_name, b.method, b.account_no
		self.total_amount = sum(flt(i.amount) for i in self.items if i.status != "Skipped")
		self.item_count = len(self.items)
		if not self.title:
			self.title = _("Payouts {0}").format(self.posting_date)
