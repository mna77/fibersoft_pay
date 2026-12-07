"""PayFast (APPS) hosted checkout: cards, wallets, bank accounts and Raast on one page."""

import hashlib
import secrets

from frappe.utils import flt, now_datetime

from fibersoft_pay.providers import http
from fibersoft_pay.providers.base import FAILED, PENDING, SUCCESS, Provider, Result

SANDBOX = "https://ipguat.apps.net.pk"
LIVE = "https://ipg1.apps.net.pk"
TOKEN_PATH = "/Ecommerce/api/Transaction/GetAccessToken"
POST_PATH = "/Ecommerce/api/Transaction/PostTransaction"


def validation_hash(basket_id, secured_key, merchant_id, err_code):
	return hashlib.sha256(f"{basket_id}|{secured_key}|{merchant_id}|{err_code}".encode()).hexdigest()


class PayFast(Provider):
	name = "PayFast"
	methods = ("card",)

	@property
	def base(self):
		return SANDBOX if self.test else LIVE

	def token(self, basket, amount):
		data = http.j(http.call("POST", self.base + TOKEN_PATH, data={"MERCHANT_ID": self.ch.merchant_id, "SECURED_KEY": self.secret("secret_key"),
			"BASKET_ID": basket, "TXNAMT": f"{flt(amount):.2f}", "CURRENCY_CODE": "PKR"}, headers={"User-Agent": "FibersoftPay/1.0"}))
		tok = data.get("ACCESS_TOKEN") or data.get("access_token")
		if not tok:
			return None, data
		return tok, data

	def start(self, txn, ctx):
		self.need("merchant_id", "secret_key")
		tok, raw = self.token(txn.txn_ref, txn.amount)
		if not tok:
			return Result(status=FAILED, message=raw.get("errorDescription") or raw.get("message") or "PayFast did not return a token", raw=raw)
		fields = {
			"MERCHANT_ID": self.ch.merchant_id, "MERCHANT_NAME": self.ch.api_username or ctx.brand or "Merchant", "TOKEN": tok, "PROCCODE": "00",
			"TXNAMT": f"{flt(txn.amount):.2f}", "CUSTOMER_MOBILE_NO": ctx.mobile or "", "CUSTOMER_EMAIL_ADDRESS": ctx.email or "",
			"SIGNATURE": secrets.token_hex(8), "VERSION": "MERCHANT-CART-0.1", "TXNDESC": (txn.get("description") or "Payment")[:100],
			"SUCCESS_URL": ctx.return_url, "FAILURE_URL": ctx.return_url, "CHECKOUT_URL": ctx.notify_url, "BASKET_ID": txn.txn_ref,
			"ORDER_DATE": now_datetime().strftime("%Y-%m-%d %H:%M:%S"), "CURRENCY_CODE": "PKR", "TRAN_TYPE": "ECOMM_PURCHASE",
		}
		return Result(status=PENDING, redirect={"url": self.base + POST_PATH, "method": "POST", "fields": fields}, message="Redirecting to secure checkout")

	def verify_return(self, params):
		basket = params.get("basket_id") or params.get("BASKET_ID")
		code = str(params.get("err_code") or params.get("ERR_CODE") or "")
		got = str(params.get("validation_hash") or "")
		expect = validation_hash(basket, self.secret("secret_key"), self.ch.merchant_id, code)
		if not got or got.lower() != expect:
			return Result(status=FAILED, message="Signature check failed", txn_ref=basket, raw=dict(params))
		ok = code in ("000", "00")
		return Result(status=SUCCESS if ok else FAILED, message=params.get("err_msg") or ("Payment successful" if ok else "Payment failed"),
			provider_ref=params.get("transaction_id"), txn_ref=basket, raw=dict(params))

	def test_connection(self):
		self.need("merchant_id", "secret_key")
		tok, raw = self.token("TEST" + now_datetime().strftime("%H%M%S"), 10)
		return Result(status=SUCCESS, message="PayFast credentials accepted") if tok else Result(status=FAILED, message=raw.get("errorDescription") or "PayFast did not accept the credentials", raw=raw)
