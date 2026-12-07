"""Easypaisa Easypay Open API (REST v4): Mobile Account push, OTC voucher, status inquiry."""

import base64

import frappe
from frappe.utils import flt

from fibersoft_pay.providers import http
from fibersoft_pay.providers.base import FAILED, PENDING, SUCCESS, Provider, Result
from fibersoft_pay.providers.jazzcash import normalize_mobile

SANDBOX = "https://easypaystg.easypaisa.com.pk/easypay-service/rest/v4/"
LIVE = "https://easypay.easypaisa.com.pk/easypay-service/rest/v4/"
MESSAGES = {"0000": "Payment successful", "0001": "System error", "0002": "Required field is missing", "0003": "Invalid order id",
	"0004": "Merchant account does not exist", "0005": "Merchant account is not active", "0006": "Store does not exist",
	"0007": "Store is not active", "0008": "Payment method not enabled", "0010": "Invalid credentials", "0013": "Low balance in customer account",
	"0014": "Account does not exist", "0015": "Customer did not approve in time", "0017": "Incomplete merchant information"}


class Easypaisa(Provider):
	name = "Easypaisa"
	methods = ("wallet", "voucher")

	@property
	def base(self):
		return SANDBOX if self.test else LIVE

	def headers(self):
		cred = base64.b64encode(f"{self.ch.api_username}:{self.secret('api_password')}".encode()).decode()
		return {"Credentials": cred, "Content-Type": "application/json"}

	def post(self, path, body, timeout=45):
		return http.j(http.call("POST", self.base + path, json=body, headers=self.headers(), timeout=timeout))

	def store(self):
		s = str(self.ch.merchant_id or "").strip()
		return int(s) if s.isdigit() else s

	def start(self, txn, ctx):
		self.need("merchant_id", "api_username", "api_password")
		amt = f"{flt(txn.amount):.1f}"
		email = ctx.email or "customer@example.com"
		if ctx.method == "voucher":
			body = {"orderId": txn.txn_ref, "storeId": self.store(), "transactionAmount": amt, "transactionType": "OTC",
				"msisdn": normalize_mobile(ctx.mobile), "emailAddress": email}
			data = self.post("initiate-otc-transaction", body)
			code = str(data.get("responseCode") or "")
			if code == "0000":
				return Result(status=PENDING, message="Pay this voucher at any Easypaisa shop or in the Easypaisa app",
					voucher={"token": data.get("paymentToken"), "expiry": data.get("paymentTokenExpiryDateTime")}, provider_ref=data.get("paymentToken"), raw=data)
			return Result(status=FAILED, message=data.get("responseDesc") or MESSAGES.get(code, "Voucher could not be created"), raw=data)
		body = {"orderId": txn.txn_ref, "storeId": self.store(), "transactionAmount": amt, "transactionType": "MA",
			"mobileAccountNo": normalize_mobile(ctx.mobile), "emailAddress": email}
		data = self.post("initiate-ma-transaction", body, timeout=100)
		code = str(data.get("responseCode") or "")
		if code == "0000":
			return Result(status=SUCCESS, message="Payment successful", provider_ref=data.get("transactionId"), raw=data)
		return Result(status=FAILED, message=data.get("responseDesc") or MESSAGES.get(code, "Payment failed"), raw=data, code=code)

	def inquire(self, txn):
		self.need("merchant_id", "api_username", "api_password")
		data = self.post("inquire-transaction", {"orderId": txn.txn_ref, "storeId": self.store(), "accountNum": self.ch.account_number or ""})
		st = str(data.get("transactionStatus") or "").upper()
		if st == "PAID":
			return Result(status=SUCCESS, message="Payment successful", provider_ref=data.get("transactionId"), raw=data)
		if st in ("FAILED", "REVERSED", "EXPIRED", "DROPPED", "DECLINED"):
			return Result(status=FAILED, message=data.get("responseDesc") or st.title(), raw=data)
		return Result(status=PENDING, message=data.get("responseDesc") or "Pending", raw=data)

	def test_connection(self):
		self.need("merchant_id", "api_username", "api_password")
		data = self.post("inquire-transaction", {"orderId": "TEST-CONNECTION", "storeId": self.store(), "accountNum": self.ch.account_number or ""})
		code = str(data.get("responseCode") or "")
		if code in ("0010", "0004", "0005", "0006", "0007", "0017") or "_text" in data:
			return Result(status=FAILED, message=data.get("responseDesc") or MESSAGES.get(code) or "Easypaisa did not accept the credentials", raw=data)
		return Result(status=SUCCESS, message=f"Easypaisa reachable ({data.get('responseDesc') or code or 'OK'})", raw=data)
