"""Generic payout API: works with any aggregator or bank API that accepts a signed JSON request.

Request  POST {api_url}
	Headers: Authorization: Bearer {public_key} (if set), X-Fibersoft-Signature: sha256=<hmac of body with secret key>
	Body:    {"reference", "beneficiary_name", "method", "account_no", "bank_name", "cnic", "amount", "currency", "narration"}
Response {"status": "success" | "pending" | "failed", "reference": "...", "message": "..."}
"""

import hashlib
import hmac
import json

from frappe.utils import flt

from fibersoft_pay.providers import http
from fibersoft_pay.providers.base import FAILED, PENDING, SUCCESS, Provider, Result


class PayoutAPI(Provider):
	name = "Payout API"
	methods = ("payout",)

	def payout(self, item, ctx):
		self.need("api_url")
		body = json.dumps({"reference": ctx.reference, "beneficiary_name": item.beneficiary_name, "method": item.method, "account_no": item.account_no,
			"bank_name": ctx.bank_name or "", "cnic": ctx.cnic or "", "amount": round(flt(item.amount), 2), "currency": "PKR", "narration": ctx.narration or ""}, separators=(",", ":")).encode()
		h = {"Content-Type": "application/json", "X-Fibersoft-Signature": "sha256=" + hmac.new((self.secret("secret_key") or "").encode(), body, hashlib.sha256).hexdigest()}
		if self.ch.public_key:
			h["Authorization"] = f"Bearer {self.ch.public_key}"
		r = http.call("POST", self.ch.api_url, data=body, headers=h)
		data = http.j(r)
		st = str(data.get("status") or "").lower()
		status = SUCCESS if st in ("success", "paid", "completed") else PENDING if st in ("pending", "processing", "queued") else FAILED
		if r.status_code >= 400 and status != FAILED:
			status = FAILED
		return Result(status=status, provider_ref=data.get("reference") or data.get("id"), message=data.get("message") or st or f"HTTP {r.status_code}", raw=data)

	def test_connection(self):
		self.need("api_url")
		return Result(status=SUCCESS, message="Payout API URL set (a real payout confirms it)")
