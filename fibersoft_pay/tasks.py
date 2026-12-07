import frappe

from fibersoft_pay.engine import checkout, links


def every_five_minutes():
	checkout.check_pending()
	links.expire_links()


def daily():
	links.send_reminders()
