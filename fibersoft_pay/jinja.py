"""Print helpers: put a 'scan to pay' QR or link on invoices. {{ pay_qr(doc) }}"""

import io

import frappe


def pay_link_url(doc):
	from fibersoft_pay.engine import links

	try:
		if links.amount_due(doc) <= 0:
			return ""
		return links.create_link(doc.doctype, doc.name).pay_url
	except Exception:
		return ""


def pay_qr(doc, size_mm=26):
	from markupsafe import Markup

	url = pay_link_url(doc)
	if not url:
		return ""
	try:
		import pyqrcode

		buf = io.BytesIO()
		pyqrcode.create(url, error="M").svg(buf, scale=1, quiet_zone=2, omithw=True, xmldecl=False, svgns=True)
		svg = buf.getvalue().decode().replace("<svg ", f'<svg style="width:{size_mm}mm;height:{size_mm}mm" ', 1)
		return Markup(f'<div style="display:inline-block;text-align:center">{svg}<div style="font-size:7pt">Scan to pay</div></div>')
	except Exception:
		return Markup(f'<a href="{url}">{url}</a>')
