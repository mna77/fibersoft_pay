import frappe
from frappe.utils import get_url


def after_install():
	ensure_roles()
	s = frappe.get_single("Pay Settings")
	company = frappe.defaults.get_global_default("company")
	defaults = {"brand_name": company or "Fibersoft", "brand_color": "#0f766e", "link_expiry_days": 7, "reminder_days": 2, "auto_payment_entry": 1, "maker_checker": 1,
		"auto_send": "Don't send", "public_site_url": get_url(),
		"whatsapp_template": "Dear {party_name}, please pay {currency} {amount} for {reference_name} securely here: {pay_url} — {brand}",
		"bulk_file_columns": "beneficiary_name,method,account_no,bank_name,amount,reference_name,row_ref"}
	for k, v in defaults.items():
		if not s.get(k):
			s.set(k, v)
	s.flags.ignore_permissions = True
	s.save()
	starter_channels()
	frappe.db.commit()


def after_migrate():
	ensure_roles()


def ensure_roles():
	for r in ("Payments Manager", "Payments User"):
		if not frappe.db.exists("Role", r):
			frappe.get_doc({"doctype": "Role", "role_name": r, "desk_access": 1}).insert(ignore_permissions=True)


def starter_channels():
	"""Disabled placeholders so the setup screen shows every option; turn on the ones you use."""
	rows = [("JazzCash", "JazzCash", "JazzCash", 1, {}), ("Easypaisa", "Easypaisa", "Easypaisa", 2, {}), ("PayFast (Card / Raast)", "PayFast", "Card, bank or Raast", 3, {}),
		("Safepay (Card)", "Safepay", "Debit / credit card", 4, {}), ("UPaisa", "Manual", "UPaisa", 5, {"manual_method": "UPaisa"}),
		("Raast ID / QR", "Manual", "Raast", 6, {"manual_method": "Raast"}), ("Bank Transfer", "Manual", "Bank transfer", 7, {"manual_method": "Bank Transfer"})]
	for name, prov, label, order, extra in rows:
		if frappe.db.exists("Pay Channel", name):
			continue
		frappe.get_doc({"doctype": "Pay Channel", "channel_name": name, "provider": prov, "display_label": label, "enabled": 0, "test_mode": 1, "sort_order": order, **extra}).insert(ignore_permissions=True)
