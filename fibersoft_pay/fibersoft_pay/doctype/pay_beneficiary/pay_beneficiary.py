import re

import frappe
from frappe import _
from frappe.model.document import Document


class PayBeneficiary(Document):
	def before_validate(self):
		if self.party_type == "Other":
			self.party = None

	def validate(self):
		acc = re.sub(r"[\s-]", "", self.account_no or "").upper()
		if self.method in ("JazzCash Wallet", "Easypaisa Wallet", "UPaisa Wallet", "Other Wallet"):
			d = re.sub(r"\D", "", acc)
			if d.startswith("92") and len(d) == 12:
				d = "0" + d[2:]
			if not re.fullmatch(r"03\d{9}", d):
				frappe.throw(_("Wallet number should look like 03XXXXXXXXX"))
			acc = d
		elif self.method == "Bank Account (IBAN)":
			if not re.fullmatch(r"PK\d{2}[A-Z]{4}[0-9A-Z]{16}", acc):
				frappe.throw(_("IBAN should be 24 characters and start with PK, e.g. PK36SCBL0000001123456702"))
		self.account_no = acc
		if self.cnic:
			c = re.sub(r"\D", "", self.cnic)
			if len(c) != 13:
				frappe.throw(_("CNIC should have 13 digits"))
			self.cnic = f"{c[:5]}-{c[5:12]}-{c[12]}"
		if self.is_default and self.party:
			frappe.db.sql("update `tabPay Beneficiary` set is_default=0 where party_type=%s and party=%s and name!=%s", (self.party_type, self.party, self.name or ""))
