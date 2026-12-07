"""Safepay hosted checkout (cards, wallets)."""

import hashlib
import hmac
from urllib.parse import urlencode

from frappe.utils import flt

from fibersoft_pay.providers import http
from fibersoft_pay.providers.base import FAILED, PENDING, SUCCESS, Provider, Result

SANDBOX = "https://sandbox.api.getsafepay.com"
LIVE = "https://api.getsafepay.com"
PAID_STATES = ("PAID", "TRACKER_ENDED", "COMPLETED", "CAPTURED")


def sign(secret, msg, algo=hashlib.sha256):
	return hmac.new((secret or "").encode(), msg if isinstance(msg, bytes) else msg.encode(), algo).hexdigest()


class Safepay(Provider):
	name = "Safepay"
	methods = ("card",)

	@property
	def base(self):
		return SANDBOX if self.test else LIVE

	@property
	def env(self):
		return "sandbox" if self.test else "production"

	def start(self, txn, ctx):
		self.need("public_key", "secret_key")
		data = http.j(http.call("POST", self.base + "/order/v1/init", json={"client": self.ch.public_key, "amount": flt(txn.amount), "currency": "PKR", "environment": self.env}))
		tracker = (data.get("data") or {}).get("token")
		if not tracker:
			return Result(status=FAILED, message=((data.get("status") or {}).get("message") if isinstance(data.get("status"), dict) else None) or "Safepay did not create a checkout", raw=data)
		q = {"env": self.env, "beacon": tracker, "source": "custom", "order_id": txn.txn_ref, "redirect_url": ctx.return_url, "cancel_url": ctx.cancel_url or ctx.return_url}
		return Result(status=PENDING, provider_ref=tracker, redirect={"url": f"{self.base}/components?{urlencode(q)}", "method": "GET"}, message="Redirecting to secure checkout")

	def verify_return(self, params):
		tracker, sig = params.get("tracker"), str(params.get("sig") or "")
		if not tracker or not hmac.compare_digest(sign(self.secret("secret_key"), tracker), sig):
			return Result(status=FAILED, message="Signature check failed", raw=dict(params), txn_ref=params.get("order_id"))
		return Result(status=SUCCESS, message="Payment successful", provider_ref=params.get("reference") or tracker, tracker=tracker,
			txn_ref=params.get("order_id"), raw=dict(params))

	def verify_webhook(self, body, signature):
		sec = self.secret("webhook_secret")
		return bool(sec and signature) and any(hmac.compare_digest(sign(sec, body, a), signature) for a in (hashlib.sha512, hashlib.sha256))

	def inquire(self, txn):
		if not txn.provider_ref:
			return Result(status=PENDING, message="Waiting for the customer")
		data = http.j(http.call("GET", f"{self.base}/order/v1/{txn.provider_ref}", headers={"X-SFPY-MERCHANT-SECRET": self.secret("secret_key")}))
		tr = (data.get("data") or {}).get("tracker") or data.get("data") or {}
		state = str(tr.get("state") or "").upper()
		if state in PAID_STATES:
			return Result(status=SUCCESS, message="Payment successful", raw=data)
		if state in ("FAILED", "CANCELLED", "EXPIRED"):
			return Result(status=FAILED, message=state.title(), raw=data)
		return Result(status=PENDING, message=state.title() or "Pending", raw=data)

	def test_connection(self):
		self.need("public_key", "secret_key")
		data = http.j(http.call("POST", self.base + "/order/v1/init", json={"client": self.ch.public_key, "amount": 10.0, "currency": "PKR", "environment": self.env}))
		ok = bool((data.get("data") or {}).get("token"))
		return Result(status=SUCCESS if ok else FAILED, message="Safepay keys accepted" if ok else "Safepay did not accept the public key", raw=data)
