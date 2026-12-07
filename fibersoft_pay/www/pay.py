import frappe

no_cache = 1
sitemap = 0


def get_context(context):
	token = frappe.form_dict.token or ""
	context.token = token
	context.no_header = 1
	context.no_breadcrumbs = 1
	try:
		from fibersoft_pay.engine.common import brand

		b = brand()
	except Exception:
		b = frappe._dict(name="Payments", color="#0f766e")
	context.brand = b
	context.csrf_token = frappe.sessions.get_csrf_token()
	context.title = f"Pay {b.name}"
	return context
