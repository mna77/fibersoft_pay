"""Fake payment platforms for tests: answers like the documented APIs and records every call."""

import json
import re

from fibersoft_pay.providers import http
from fibersoft_pay.providers.jazzcash import secure_hash

SALT = "salt123"


class Resp:
	def __init__(self, status=200, body=None, headers=None):
		self.status_code = status
		self._b = body if body is not None else {}
		self.headers = headers or {}
		self.text = json.dumps(self._b) if not isinstance(self._b, str) else self._b

	def json(self):
		if isinstance(self._b, str):
			raise ValueError
		return self._b


class Router:
	def __init__(self):
		self.routes, self.calls = [], []

	def on(self, method, pattern, fn):
		self.routes.insert(0, (method, re.compile(pattern), fn))

	def __call__(self, method, url, **kw):
		self.calls.append({"method": method, "url": url, **{k: v for k, v in kw.items() if k != "timeout"}})
		for m, rx, fn in self.routes:
			if m == method and rx.search(url):
				out = fn(url=url, **kw)
				return out if isinstance(out, Resp) else Resp(200, out)
		return Resp(404, {"message": f"no route {method} {url}"})

	def find(self, method, pattern):
		rx = re.compile(pattern)
		return [c for c in self.calls if c["method"] == method and rx.search(c["url"])]


def signed(d):
	d = dict(d)
	d["pp_SecureHash"] = secure_hash(SALT, d)
	return d


STATE = {"jc_wallet": "000", "jc_inquiry": "000", "ep_ma": "0000", "ep_status": "PAID", "sf_state": "PAID", "payout": "success"}


def install():
	r = Router()
	http.transport = r
	# JazzCash
	r.on("POST", r"sandbox\.jazzcash\.com\.pk/ApplicationAPI/API/2.0/Purchase/DoMWalletTransaction",
		lambda **k: signed({"pp_ResponseCode": STATE["jc_wallet"], "pp_ResponseMessage": "Thank you for Using JazzCash" if STATE["jc_wallet"] == "000" else "Pending",
			"pp_TxnRefNo": k["json"]["pp_TxnRefNo"], "pp_RetreivalReferenceNo": "RRN" + k["json"]["pp_TxnRefNo"][-6:], "pp_Amount": k["json"]["pp_Amount"]}))
	r.on("POST", r"sandbox\.jazzcash\.com\.pk/ApplicationAPI/API/PaymentInquiry/Inquire",
		lambda **k: {"pp_ResponseCode": "000", "pp_ResponseMessage": "Success", "pp_PaymentResponseCode": STATE["jc_inquiry"], "pp_Status": "Completed" if STATE["jc_inquiry"] == "000" else "Pending",
			"pp_RetreivalReferenceNo": "RRN-INQ"})
	# Easypaisa
	r.on("POST", r"easypaystg\.easypaisa\.com\.pk/easypay-service/rest/v4/initiate-ma-transaction",
		lambda **k: {"orderId": k["json"]["orderId"], "storeId": k["json"]["storeId"], "transactionId": "EP" + k["json"]["orderId"][-6:], "responseCode": STATE["ep_ma"],
			"responseDesc": "SUCCESS" if STATE["ep_ma"] == "0000" else "Low balance"})
	r.on("POST", r"easypaystg\.easypaisa\.com\.pk/easypay-service/rest/v4/initiate-otc-transaction",
		lambda **k: {"orderId": k["json"]["orderId"], "responseCode": "0000", "responseDesc": "SUCCESS", "paymentToken": "48291736", "paymentTokenExpiryDateTime": "20261210 235959"})
	r.on("POST", r"easypaystg\.easypaisa\.com\.pk/easypay-service/rest/v4/inquire-transaction",
		lambda **k: {"orderId": k["json"]["orderId"], "responseCode": "0000", "transactionStatus": STATE["ep_status"], "transactionId": "EPINQ1", "responseDesc": "SUCCESS"})
	# PayFast
	r.on("POST", r"ipguat\.apps\.net\.pk/Ecommerce/api/Transaction/GetAccessToken", lambda **k: {"MERCHANT_ID": k["data"]["MERCHANT_ID"], "ACCESS_TOKEN": "PFTOKEN123"})
	# Safepay
	r.on("POST", r"sandbox\.api\.getsafepay\.com/order/v1/init", lambda **k: {"data": {"token": "track_abc123"}, "status": {"message": "success"}})
	r.on("GET", r"sandbox\.api\.getsafepay\.com/order/v1/track_abc123", lambda **k: {"data": {"tracker": {"state": STATE["sf_state"]}}})
	# Payout API
	r.on("POST", r"payouts\.example\.com/send", lambda **k: {"status": STATE["payout"], "reference": "PAYOUT-" + json.loads(k["data"])["reference"], "message": "ok"})
	return r


def uninstall():
	http.transport = http._transport
