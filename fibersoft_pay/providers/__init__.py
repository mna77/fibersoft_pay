"""Provider registry."""

import frappe


def get_provider(channel):
	from fibersoft_pay.providers import easypaisa, jazzcash, manual, payfast, payout_api, safepay

	if isinstance(channel, str):
		channel = frappe.get_doc("Pay Channel", channel)
	reg = {"JazzCash": jazzcash.JazzCash, "Easypaisa": easypaisa.Easypaisa, "PayFast": payfast.PayFast, "Safepay": safepay.Safepay,
		"Manual": manual.Manual, "Payout API": payout_api.PayoutAPI}
	cls = reg.get(channel.provider)
	if not cls:
		frappe.throw(f"Unknown provider {channel.provider}")
	return cls(channel)
