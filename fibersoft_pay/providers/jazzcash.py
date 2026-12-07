"""JazzCash Merchant API: Mobile Wallet (REST v2.0, CNIC), hosted page (cards / wallet), status inquiry."""

import hashlib
import hmac

from frappe.utils import cint, flt, get_datetime, now_datetime

from fibersoft_pay.providers import http
from fibersoft_pay.providers.base import FAILED, PENDING, SUCCESS, Provider, Result

SANDBOX = "https://sandbox.jazzcash.com.pk"
LIVE = "https://payments.jazzcash.com.pk"
WALLET_PATH = "/ApplicationAPI/API/2.0/Purchase/DoMWalletTransaction"
INQUIRY_PATH = "/ApplicationAPI/API/PaymentInquiry/Inquire"
HOSTED_PATH = "/CustomerPortal/transactionmanagement/merchantform/"
PENDING_CODES = ("124", "157", "210")
MESSAGES = {"000": "Payment successful", "121": "Transaction failed", "124": "Waiting for the customer to approve on the phone",
	"157": "Waiting for the customer to approve on the phone", "199": "Transaction declined", "349": "Insufficient balance in wallet",
	"110": "Invalid request", "115": "Invalid amount", "401": "Invalid credentials", "999": "Transaction failed"}


def secure_hash(salt, data):
	"""HMAC-SHA256 over salt & sorted non-empty pp*/ppmpf* values, keyed with the integrity salt (uppercase hex)."""
	parts = [str(data[k]) for k in sorted(data) if k.lower().startswith("pp") and k != "pp_SecureHash" and data[k] not in (None, "")]
	msg = "&".join([salt] + parts)
	return hmac.new(salt.encode(), msg.encode(), hashlib.sha256).hexdigest().upper()


def paisa(amount):
	return str(int(round(flt(amount) * 100)))


def stamp(dt):
	return get_datetime(dt).strftime("%Y%m%d%H%M%S")


class JazzCash(Provider):
	name = "JazzCash"
	methods = ("wallet", "card")

	@property
	def base(self):
		return SANDBOX if self.test else LIVE

	def common(self, txn, extra=None):
		now = now_datetime()
		from datetime import timedelta

		d = {
			"pp_Language": "EN", "pp_MerchantID": self.ch.merchant_id, "pp_SubMerchantID": "", "pp_Password": self.secret("api_password"),
			"pp_TxnRefNo": txn.txn_ref, "pp_Amount": paisa(txn.amount), "pp_TxnCurrency": "PKR", "pp_TxnDateTime": stamp(now),
			"pp_BillReference": (txn.get("bill_ref") or txn.txn_ref)[:20], "pp_Description": (txn.get("description") or "Payment")[:100],
			"pp_TxnExpiryDateTime": stamp(now + timedelta(hours=24)), "ppmpf_1": txn.get("pay_link") or "",
		}
		d.update(extra or {})
		d["pp_SecureHash"] = secure_hash(self.secret("secret_key"), d)
		return d

	def start(self, txn, ctx):
		self.need("merchant_id", "api_password", "secret_key")
		if ctx.method == "card":
			fields = self.common(txn, {"pp_Version": "1.1", "pp_TxnType": "MPAY", "pp_ReturnURL": ctx.return_url, "pp_DiscountedAmount": "", "pp_DiscountBank": ""})
			return Result(status=PENDING, redirect={"url": self.base + HOSTED_PATH, "method": "POST", "fields": fields}, message="Redirecting to JazzCash")
		mobile = normalize_mobile(ctx.mobile)
		cnic = "".join(c for c in str(ctx.cnic or "") if c.isdigit())[-6:]
		if len(cnic) != 6:
			return Result(status=FAILED, message="Enter the last 6 digits of the CNIC registered with your JazzCash account")
		body = self.common(txn, {"pp_MobileNumber": mobile, "pp_CNIC": cnic, "pp_DiscountedAmount": ""})
		r = http.call("POST", self.base + WALLET_PATH, json=body, headers={"Content-Type": "application/json"}, timeout=100)
		data = http.j(r)
		return self.interpret(data, verify=True)

	def interpret(self, data, verify=False, code_key="pp_ResponseCode"):
		code = str(data.get(code_key) or "")
		if verify and data.get("pp_SecureHash") and secure_hash(self.secret("secret_key"), data) != str(data["pp_SecureHash"]).upper():
			return Result(status=FAILED, message="JazzCash response failed signature check", raw=data)
		msg = data.get("pp_ResponseMessage") or MESSAGES.get(code) or "Transaction failed"
		status = SUCCESS if code == "000" else PENDING if code in PENDING_CODES else FAILED
		return Result(status=status, message=msg, provider_ref=data.get("pp_RetreivalReferenceNo") or data.get("pp_TxnRefNo"), raw=data, code=code)

	def inquire(self, txn):
		self.need("merchant_id", "api_password", "secret_key")
		body = {"pp_TxnRefNo": txn.txn_ref, "pp_MerchantID": self.ch.merchant_id, "pp_Password": self.secret("api_password")}
		body["pp_SecureHash"] = secure_hash(self.secret("secret_key"), body)
		data = http.j(http.call("POST", self.base + INQUIRY_PATH, json=body, headers={"Content-Type": "application/json"}))
		if str(data.get("pp_ResponseCode")) != "000":
			return Result(status=PENDING, message=data.get("pp_ResponseMessage") or "Inquiry failed", raw=data)
		pay_code = str(data.get("pp_PaymentResponseCode") or "")
		st = str(data.get("pp_Status") or "").lower()
		if pay_code == "000" or st == "completed":
			return Result(status=SUCCESS, message="Payment successful", provider_ref=data.get("pp_RetreivalReferenceNo"), raw=data)
		if pay_code in PENDING_CODES or st in ("pending", ""):
			return Result(status=PENDING, message=data.get("pp_PaymentResponseMessage") or "Pending", raw=data)
		return Result(status=FAILED, message=data.get("pp_PaymentResponseMessage") or MESSAGES.get(pay_code, "Transaction failed"), raw=data)

	def verify_return(self, params):
		data = {k: v for k, v in params.items() if k.startswith("pp")}
		if not data.get("pp_SecureHash") or secure_hash(self.secret("secret_key"), data) != str(data["pp_SecureHash"]).upper():
			return Result(status=FAILED, message="Signature check failed", raw=data, txn_ref=data.get("pp_TxnRefNo"))
		res = self.interpret(data)
		res.txn_ref = data.get("pp_TxnRefNo")
		return res

	def test_connection(self):
		self.need("merchant_id", "api_password", "secret_key")
		txn = {"txn_ref": "TEST" + stamp(now_datetime())}
		res = self.inquire(__import__("frappe")._dict(txn))
		raw = res.raw or {}
		code = str(raw.get("pp_ResponseCode") or "")
		if code in ("000", "124", "199", "130", "357", "200", "201") or raw.get("pp_ResponseMessage"):
			bad = any(w in str(raw.get("pp_ResponseMessage", "")).lower() for w in ("hash", "password", "merchant", "credential"))
			if not bad:
				return Result(status=SUCCESS, message=f"JazzCash reachable ({raw.get('pp_ResponseMessage') or 'OK'})")
		return Result(status=FAILED, message=raw.get("pp_ResponseMessage") or "JazzCash did not accept the credentials", raw=raw)


def normalize_mobile(m):
	d = "".join(c for c in str(m or "") if c.isdigit())
	if d.startswith("92") and len(d) == 12:
		d = "0" + d[2:]
	if len(d) == 10 and d.startswith("3"):
		d = "0" + d
	return d
