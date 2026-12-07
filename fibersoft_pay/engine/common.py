import secrets

import frappe
from frappe.utils import get_url, now_datetime


def settings():
	return frappe.get_cached_doc("Pay Settings")


def base_url():
	return (settings().public_site_url or get_url()).rstrip("/")


def new_token():
	return secrets.token_urlsafe(24)


def new_txn_ref():
	"""20 characters, letters and digits only (accepted by every platform)."""
	return ("FP" + now_datetime().strftime("%y%m%d%H%M%S") + secrets.token_hex(3).upper())[:20]


def brand():
	s = settings()
	company = frappe.defaults.get_global_default("company")
	return frappe._dict(name=s.brand_name or company or "Fibersoft", logo=s.brand_logo or (frappe.db.get_value("Company", company, "company_logo") if company and frappe.db.exists("DocType", "Company") else None),
		color=s.brand_color or "#0f766e", phone=s.support_phone)


def has_erp():
	return frappe.db.exists("DocType", "Payment Entry") and "erpnext" in frappe.get_installed_apps()
