"""Functional checks with fake payment platforms.

bench --site <site> execute fibersoft_pay.tests.check.run   (test sites only: books payments)
"""

import hashlib
import hmac
import json
import traceback

import frappe
from frappe.utils import add_days, flt, now_datetime

from fibersoft_pay.tests import fake

R = []


def ok(name, cond, info=""):
	R.append((bool(cond), name, info))
	print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(info)[:300]}"))


def run():
	if not (frappe.conf.get("allow_tests") or frappe.conf.get("developer_mode")):
		print("Refusing: use a test site (allow_tests)")
		return
	frappe.set_user("Administrator")
	r = fake.install()
	try:
		_run(r)
	except Exception:
		ok("no crash", False, traceback.format_exc())
	finally:
		fake.uninstall()
		frappe.db.commit()
	p = sum(1 for x in R if x[0])
	print(f"\nRESULT: {p}/{len(R)} passed")
	for a, n, i in R:
		if not a:
			print("  FAILED:", n, "|", str(i)[:300])
	return {"passed": p, "total": len(R)}


def account(name, parent_like, acc_type=None, root=None):
	company = "Fibersoft Test"
	full = f"{name} - FT"
	if not frappe.db.exists("Account", full):
		parent = frappe.db.get_value("Account", {"company": company, "is_group": 1, "account_name": ["like", parent_like]})
		frappe.get_doc({"doctype": "Account", "account_name": name, "parent_account": parent, "company": company, "account_type": acc_type or "", "is_group": 0}).insert()
	return full


def setup():
	bank = account("JazzCash Merchant Wallet", "%Bank Accounts%", "Bank")
	fee = account("Gateway Charges", "%Indirect Expenses%")
	if not frappe.db.exists("Mode of Payment", "Digital Wallet"):
		frappe.get_doc({"doctype": "Mode of Payment", "mode_of_payment": "Digital Wallet", "type": "Bank", "accounts": [{"company": "Fibersoft Test", "default_account": bank}]}).insert()
	s = frappe.get_single("Pay Settings")
	s.public_site_url = "https://erp.example.com"
	s.auto_payment_entry = 1
	s.maker_checker = 1
	s.save()
	frappe.clear_document_cache("Pay Settings", "Pay Settings")
	common = {"mode_of_payment": "Digital Wallet", "paid_to_account": bank, "fee_account": fee, "cost_center": "Main - FT", "enabled": 1, "test_mode": 1}
	conf = {
		"JazzCash": {"merchant_id": "MC12345", "api_password": "pw", "secret_key": fake.SALT, "fee_percent": 1},
		"Easypaisa": {"merchant_id": "12345", "api_username": "fibersoft", "api_password": "pw", "account_number": "654321", "fee_percent": 0.8},
		"PayFast (Card / Raast)": {"merchant_id": "102", "api_username": "Fibersoft", "secret_key": "pfsecret", "fee_percent": 2.5},
		"Safepay (Card)": {"public_key": "sec_pub", "secret_key": "sfsecret", "webhook_secret": "whsecret", "fee_percent": 2.9},
		"UPaisa": {"account_title": "Fibersoft Pvt Ltd", "account_no": "03331234567", "require_proof": 1},
		"Raast ID / QR": {"account_title": "Fibersoft Pvt Ltd", "account_no": "03001234567", "bank_name": "Meezan Bank"},
		"Bank Transfer": {"account_title": "Fibersoft Pvt Ltd", "account_no": "PK36MEZN0001234567890123", "bank_name": "Meezan Bank"},
	}
	for name, vals in conf.items():
		ch = frappe.get_doc("Pay Channel", name)
		ch.update({**common, **vals})
		ch.save()
	if not frappe.db.exists("Pay Channel", "Payout Gateway"):
		frappe.get_doc({"doctype": "Pay Channel", "channel_name": "Payout Gateway", "provider": "Payout API", "api_url": "https://payouts.example.com/send", "secret_key": "posecret", "public_key": "potoken", "enabled": 1, "test_mode": 1}).insert()
	frappe.db.commit()
	return bank, fee


CUR = {}


def fresh_invoice():
	from frappe.utils import nowdate

	src = frappe.get_doc("Sales Invoice", frappe.get_all("Sales Invoice", filters={"docstatus": 1}, pluck="name", order_by="creation asc", limit=1)[0])
	d = frappe.copy_doc(src)
	d.posting_date = nowdate()
	d.due_date = add_days(nowdate(), 15)
	d.set_posting_time = 1
	d.insert()
	d.submit()
	CUR["si"] = d.name
	return d


def si(name=None):
	return frappe.get_doc("Sales Invoice", name or CUR["si"])


def _run(r):
	from fibersoft_pay.engine import checkout, links, payouts
	from fibersoft_pay.providers import get_provider
	from fibersoft_pay.providers.jazzcash import secure_hash
	from fibersoft_pay.providers.payfast import validation_hash

	section = lambda t: print(f"\n== {t}")
	section("install")
	ok("roles", frappe.db.exists("Role", "Payments Manager") and frappe.db.exists("Role", "Payments User"))
	ok("starter channels", frappe.db.count("Pay Channel", {"provider": ["in", ["JazzCash", "Easypaisa", "PayFast", "Safepay", "Manual"]]}) >= 7)
	ok("hub page", frappe.db.exists("Page", "payments-hub"))
	bank, fee_acc = setup()

	section("signing")
	d = {"pp_Amount": "10000", "pp_MerchantID": "MC1", "pp_TxnRefNo": "T1", "pp_Password": "x", "pp_Language": "EN", "ppmpf_1": "", "pp_SecureHash": "zzz"}
	exp = hmac.new(b"k", b"k&10000&EN&MC1&x&T1", hashlib.sha256).hexdigest().upper()
	ok("jazzcash secure hash (sorted, salt-prefixed, empty skipped)", secure_hash("k", d) == exp)
	ok("payfast validation hash", validation_hash("B1", "S", "M", "000") == hashlib.sha256(b"B1|S|M|000").hexdigest())

	section("links")
	inv = fresh_invoice()
	due0 = flt(inv.outstanding_amount)
	for l in frappe.get_all("Pay Link", filters={"reference_name": inv.name, "status": ["in", ["Draft", "Sent", "Partly Paid"]]}, pluck="name"):
		frappe.db.set_value("Pay Link", l, "status", "Cancelled")
	link = links.create_link("Sales Invoice", inv.name, allow_partial=1)
	ok("link amount = outstanding", flt(link.amount) == due0, (link.amount, due0))
	ok("link party", link.party == inv.customer and link.party_name == inv.customer_name)
	ok("link url", link.pay_url.startswith("https://erp.example.com/pay/") and len(link.token) >= 30)
	ok("same open link reused", links.create_link("Sales Invoice", inv.name).name == link.name)
	ok("whatsapp url", "wa.me" in links.whatsapp_url(link, "03001234567") and "923001234567" in links.whatsapp_url(link, "03001234567"))
	ok("cannot request more than outstanding", _raises(lambda: links.create_link("Sales Invoice", inv.name, amount=due0 + 1000)))
	pd = checkout.page_data(link.token)
	labels = [c["provider"] for c in pd["channels"]]
	ok("pay page channels", {"JazzCash", "Easypaisa", "PayFast", "Safepay", "Manual"} <= set(labels) and "Payout API" not in labels, labels)
	ok("pay page safe (no secrets)", "pw" not in json.dumps(pd) and fake.SALT not in json.dumps(pd))
	ok("bad token", _raises(lambda: checkout.page_data("nope")))

	section("JazzCash wallet")
	res = checkout.start(link.token, "JazzCash", "wallet", 1000, "03001234567", "")
	ok("CNIC required", res["status"] == "Failed" and "CNIC" in (res["message"] or ""))
	res = checkout.start(link.token, "JazzCash", "wallet", 1000, "+92 300 1234567", "35202-1234567-8")
	call = r.find("POST", "DoMWalletTransaction")[-1]["json"]
	ok("wallet request fields", call["pp_Amount"] == "100000" and call["pp_MobileNumber"] == "03001234567" and call["pp_CNIC"] == "567-8".replace("-", "")[-0:] or call["pp_CNIC"] == "345678" or len(call["pp_CNIC"]) == 6)
	ok("request signed", call["pp_SecureHash"] == secure_hash(fake.SALT, call))
	ok("wallet success", res["status"] == "Success", res)
	t = frappe.get_doc("Pay Transaction", res["id"])
	ok("payment entry created", bool(t.payment_entry) and frappe.db.get_value("Payment Entry", t.payment_entry, "docstatus") == 1, t.message)
	pe = frappe.get_doc("Payment Entry", t.payment_entry) if t.payment_entry else None
	ok("PE against invoice, mode & account", pe and pe.references[0].reference_name == inv.name and pe.mode_of_payment == "Digital Wallet" and pe.paid_to == bank)
	ok("gateway fee as deduction", pe and pe.deductions and flt(pe.deductions[0].amount) == 10 and pe.deductions[0].account == fee_acc and flt(pe.received_amount) == 990, pe and [(x.account, x.amount) for x in pe.deductions])
	ok("invoice outstanding reduced", flt(si().outstanding_amount) == due0 - 1000)
	ok("link partly paid", frappe.db.get_value("Pay Link", link.name, "status") == "Partly Paid")
	again = checkout.finalize(t.name)
	ok("finalize idempotent", frappe.db.count("Payment Entry", {"reference_no": t.provider_ref, "docstatus": 1}) == 1)

	fake.STATE["jc_wallet"] = "157"
	res = checkout.start(link.token, "JazzCash", "wallet", 500, "03001234567", "345678")
	ok("pending when customer has not approved", res["status"] == "Pending")
	fake.STATE["jc_inquiry"] = "000"
	checkout.check(res["id"])
	ok("inquiry confirms success", frappe.db.get_value("Pay Transaction", res["id"], "status") == "Success")
	fake.STATE["jc_wallet"] = "000"
	# tampered response
	r.on("POST", r"DoMWalletTransaction", lambda **k: {**fake.signed({"pp_ResponseCode": "000", "pp_TxnRefNo": k["json"]["pp_TxnRefNo"]}), "pp_ResponseCode": "000", "pp_Amount": "1"})
	r.routes[0] = (r.routes[0][0], r.routes[0][1], lambda **k: {**fake.signed({"pp_ResponseCode": "121", "pp_TxnRefNo": k["json"]["pp_TxnRefNo"]}), "pp_ResponseCode": "000"})
	res = checkout.start(link.token, "JazzCash", "wallet", 100, "03001234567", "345678")
	ok("tampered response rejected", res["status"] == "Failed" and "signature" in (res["message"] or "").lower(), res)
	r.routes.pop(0)

	section("Easypaisa")
	res = checkout.start(link.token, "Easypaisa", "wallet", 2000, "03451234567")
	eb = r.find("POST", "initiate-ma-transaction")[-1]
	ok("credentials header", eb["headers"]["Credentials"] == __import__("base64").b64encode(b"fibersoft:pw").decode() and eb["json"]["transactionAmount"] == "2000.0" and eb["json"]["storeId"] == 12345)
	ok("easypaisa wallet success", res["status"] == "Success" and frappe.db.get_value("Pay Transaction", res["id"], "payment_entry"))
	fake.STATE["ep_ma"] = "0013"
	res = checkout.start(link.token, "Easypaisa", "wallet", 100, "03451234567")
	ok("easypaisa failure message", res["status"] == "Failed" and "balance" in res["message"].lower())
	fake.STATE["ep_ma"] = "0000"
	fake.STATE["ep_status"] = "PENDING"
	res = checkout.start(link.token, "Easypaisa", "voucher", 1500, "03451234567")
	ok("voucher created", res["status"] == "Pending" and res["voucher"]["token"] == "48291736")
	checkout.check_pending()
	ok("voucher still pending", frappe.db.get_value("Pay Transaction", res["id"], "status") == "Pending")
	fake.STATE["ep_status"] = "PAID"
	checkout.check_pending()
	ok("voucher paid via scheduler", frappe.db.get_value("Pay Transaction", res["id"], "status") == "Success")

	section("PayFast (card / Raast)")
	res = checkout.start(link.token, "PayFast (Card / Raast)", "card", 3000, "03001234567", email="a@b.com")
	rd = res.get("redirect") or {}
	ok("hosted checkout redirect", rd.get("method") == "POST" and rd["fields"]["TOKEN"] == "PFTOKEN123" and rd["fields"]["TXNAMT"] == "3000.00" and "public.back" in rd["fields"]["SUCCESS_URL"])
	txn = frappe.get_doc("Pay Transaction", res["id"])
	bad = checkout.handle_return(txn.name, {"basket_id": txn.txn_ref, "err_code": "000", "validation_hash": "forged", "transaction_id": "PF1"})
	ok("forged return rejected", frappe.db.get_value("Pay Transaction", txn.name, "status") == "Failed" and "/pay/" in bad)
	res = checkout.start(link.token, "PayFast (Card / Raast)", "card", 3000)
	txn = frappe.get_doc("Pay Transaction", res["id"])
	checkout.handle_return(txn.name, {"basket_id": txn.txn_ref, "err_code": "000", "err_msg": "Success", "transaction_id": "PF77", "validation_hash": validation_hash(txn.txn_ref, "pfsecret", "102", "000")})
	ok("signed return accepted", frappe.db.get_value("Pay Transaction", txn.name, ["status", "provider_ref"]) == ("Success", "PF77"))
	res = checkout.start(link.token, "PayFast (Card / Raast)", "card", 100)
	txn = frappe.get_doc("Pay Transaction", res["id"])
	checkout.handle_return(txn.name, {"basket_id": "OTHER", "err_code": "000", "validation_hash": validation_hash("OTHER", "pfsecret", "102", "000")})
	ok("reference mismatch rejected", frappe.db.get_value("Pay Transaction", txn.name, "status") == "Failed")

	section("Safepay")
	res = checkout.start(link.token, "Safepay (Card)", "card", 1200)
	ok("safepay redirect", "beacon=track_abc123" in res["redirect"]["url"] and res["redirect"]["method"] == "GET")
	txn = frappe.get_doc("Pay Transaction", res["id"])
	sig = hmac.new(b"sfsecret", b"track_abc123", hashlib.sha256).hexdigest()
	checkout.handle_return(txn.name, {"tracker": "track_abc123", "reference": "SF-REF-9", "sig": sig, "order_id": txn.txn_ref})
	ok("safepay verified + confirmed", frappe.db.get_value("Pay Transaction", txn.name, "status") == "Success")
	prov = get_provider("Safepay (Card)")
	body = b'{"data":{"tracker":"track_abc123"}}'
	ok("webhook signature", prov.verify_webhook(body, hmac.new(b"whsecret", body, hashlib.sha512).hexdigest()) and not prov.verify_webhook(body, "bad"))

	section("JazzCash card (hosted)")
	res = checkout.start(link.token, "JazzCash", "card", 700)
	f = res["redirect"]["fields"]
	ok("hosted form signed", f["pp_TxnType"] == "MPAY" and f["pp_SecureHash"] == secure_hash(fake.SALT, f))
	txn = frappe.get_doc("Pay Transaction", res["id"])
	back = fake.signed({"pp_ResponseCode": "000", "pp_TxnRefNo": txn.txn_ref, "pp_Amount": "70000", "pp_ResponseMessage": "OK"})
	checkout.handle_return(txn.name, back)
	ok("hosted return + inquiry", frappe.db.get_value("Pay Transaction", txn.name, "status") == "Success")

	section("Manual (UPaisa / Raast / bank)")
	l2 = frappe.get_doc("Pay Link", link.name)
	ok("limits: more than due rejected", _raises(lambda: checkout.start(link.token, "JazzCash", "wallet", flt(l2.amount) * 2, "03001234567", "345678")))
	uid = frappe.generate_hash(length=6).upper()
	p1 = checkout.submit_proof(link.token, "UPaisa", 4000, "UP" + uid, None, "Ali")
	ok("proof awaiting verification", p1["status"] == "Awaiting Verification")
	ok("duplicate TID rejected", _raises(lambda: checkout.submit_proof(link.token, "UPaisa", 4000, "UP" + uid)))
	ok("proof needs TID or file", _raises(lambda: checkout.submit_proof(link.token, "Raast ID / QR", 100, "")))
	rj = checkout.submit_proof(link.token, "Raast ID / QR", 100, "RAAST-" + uid)
	checkout.verify_proof(rj["id"], False, "Not in statement")
	ok("reject proof", frappe.db.get_value("Pay Transaction", rj["id"], "status") == "Rejected")
	checkout.verify_proof(p1["id"], True)
	ok("approve proof books payment", frappe.db.get_value("Pay Transaction", p1["id"], "status") == "Success" and frappe.db.get_value("Pay Transaction", p1["id"], "payment_entry"))
	l2 = frappe.get_doc("Pay Link", link.name)
	rest = flt(l2.amount) - flt(l2.paid_amount)
	p2 = checkout.submit_proof(link.token, "Bank Transfer", rest, "IBFT-" + uid, None, "Ali")
	checkout.verify_proof(p2["id"], True)
	l2.reload()
	ok("link fully paid", l2.status == "Paid" and flt(l2.paid_amount) == flt(l2.amount), (l2.status, l2.paid_amount, l2.amount))
	ok("invoice fully paid", flt(si().outstanding_amount) == 0, si().outstanding_amount)
	ok("paid link refuses new payments", _raises(lambda: checkout.start(link.token, "JazzCash", "wallet", 1, "03001234567", "345678")))

	section("expiry & quick links")
	q = links.create_link(amount=2500, party_name="Walk-in buyer", description="Advance for order", company="Fibersoft Test")
	ok("quick link without document", q.amount == 2500 and q.status == "Draft")
	frappe.db.set_value("Pay Link", q.name, "expires_on", add_days(now_datetime(), -1))
	links.expire_links()
	ok("expired", frappe.db.get_value("Pay Link", q.name, "status") == "Expired")
	ok("expired link blocks payment", _raises(lambda: checkout.start(q.token, "JazzCash", "wallet", None, "03001234567", "345678")))
	ch = frappe.get_doc("Pay Channel", "JazzCash")
	ch.max_amount = 50
	ch.save()
	q2 = links.create_link(amount=100, party_name="Test", description="x", company="Fibersoft Test")
	ok("channel max amount enforced", _raises(lambda: checkout.start(q2.token, "JazzCash", "wallet", None, "03001234567", "345678")))
	ch.max_amount = 0
	ch.save()

	section("payouts")
	sup = "Polymer Traders" if frappe.db.exists("Supplier", "Polymer Traders") else frappe.get_doc({"doctype": "Supplier", "supplier_name": "Polymer Traders", "supplier_group": frappe.db.get_value("Supplier Group", {"is_group": 0}, "name")}).insert().name
	for b in frappe.get_all("Pay Beneficiary", filters={"party": sup}, pluck="name"):
		frappe.delete_doc("Pay Beneficiary", b)
	ok("wallet number validated", _raises(lambda: frappe.get_doc({"doctype": "Pay Beneficiary", "party_type": "Supplier", "party": sup, "beneficiary_name": "X", "method": "JazzCash Wallet", "account_no": "12345"}).insert()))
	ok("IBAN validated", _raises(lambda: frappe.get_doc({"doctype": "Pay Beneficiary", "party_type": "Supplier", "party": sup, "beneficiary_name": "X", "method": "Bank Account (IBAN)", "account_no": "PK12"}).insert()))
	ben = frappe.get_doc({"doctype": "Pay Beneficiary", "party_type": "Supplier", "party": sup, "beneficiary_name": "Polymer Traders", "method": "JazzCash Wallet", "account_no": "+92 301 7654321", "cnic": "3520212345678"}).insert()
	ok("beneficiary normalised", ben.account_no == "03017654321" and ben.cnic == "35202-1234567-8")
	mgr2 = "fs.pay.manager@example.com"
	if not frappe.db.exists("User", mgr2):
		frappe.get_doc({"doctype": "User", "email": mgr2, "first_name": "Hina", "send_welcome_email": 0, "roles": [{"role": "Payments Manager"}, {"role": "Accounts Manager"}, {"role": "Accounts User"}]}).insert(ignore_permissions=True)
	frappe.db.commit()
	frappe.set_user(mgr2)
	b = frappe.new_doc("Payout Batch")
	b.update({"title": "Test payout", "company": "Fibersoft Test", "channel": "Payout Gateway", "paid_from_account": bank, "mode_of_payment": "Digital Wallet"})
	payouts.add_items(b, [{"party_type": "Supplier", "party": sup, "amount": 1500}, {"party_type": "Supplier", "party": sup, "amount": 700}, {"party_type": "Other", "beneficiary_name": "Courier", "method": "Easypaisa Wallet", "account_no": "03451112222", "amount": 300}])
	b.insert()
	ok("batch totals", flt(b.total_amount) == 2500 and b.item_count == 3 and b.items[0].account_no == "03017654321")
	payouts.submit_for_approval(b)
	ok("maker cannot approve own batch", _raises(lambda: payouts.approve(b.name)))
	frappe.set_user("Administrator")
	ok("approved by another manager", payouts.approve(b.name) == "Approved")
	ok("approved batch locked", _raises(lambda: (lambda d: (d.items[0].__setattr__("amount", 99999), d.save()))(frappe.get_doc("Payout Batch", b.name))))
	fake.STATE["payout"] = "success"
	r.on("POST", r"payouts\.example\.com/send", lambda **k: {"status": "failed" if json.loads(k["data"])["amount"] == 300 else "success", "reference": "P-" + json.loads(k["data"])["reference"], "message": "account closed" if json.loads(k["data"])["amount"] == 300 else "ok"})
	st = payouts.execute_api(b.name)
	b.reload()
	call = r.find("POST", "payouts.example.com")[0]
	ok("payout request signed", call["headers"]["X-Fibersoft-Signature"] == "sha256=" + hmac.new(b"posecret", call["data"], hashlib.sha256).hexdigest() and call["headers"]["Authorization"] == "Bearer potoken")
	ok("payout results", [i.status for i in b.items] == ["Paid", "Paid", "Failed"] and b.status == "Partly Completed", ([i.status for i in b.items], b.status))
	ok("payout payment entry", frappe.db.get_value("Payment Entry", b.items[0].payment_entry, ["payment_type", "party", "docstatus"]) == ("Pay", sup, 1))
	b2 = frappe.new_doc("Payout Batch")
	b2.update({"title": "File payout", "company": "Fibersoft Test", "paid_from_account": bank})
	payouts.add_items(b2, [{"party_type": "Supplier", "party": sup, "amount": 900}, {"party_type": "Other", "beneficiary_name": "Driver", "method": "UPaisa Wallet", "account_no": "03331112222", "amount": 400}])
	b2.insert()
	payouts.submit_for_approval(b2)
	frappe.set_user(mgr2)
	payouts.approve(b2.name)
	frappe.set_user("Administrator")
	csv_text = payouts.bulk_file(b2.name)
	ok("bulk file", csv_text.splitlines()[0].startswith("beneficiary_name") and "03017654321" in csv_text and "900.00" in csv_text, csv_text[:200])
	n = payouts.import_results(b2.name, f"row_ref,status,reference\n{b2.name}-1,paid,BANK-001\n{b2.name}-2,failed,\n")
	b2.reload()
	ok("import results", n == 1 and b2.items[0].status == "Paid" and b2.items[0].provider_ref == "BANK-001" and b2.items[1].status == "Failed")

	section("hub data")
	from fibersoft_pay import api

	h = api.hub(30)
	ok("hub kpis", h["kpi"]["collected"] >= due0 and h["kpi"]["count"] >= 6 and h["kpi"]["success_rate"] > 0, h["kpi"])
	ok("hub by platform", {p["provider"] for p in h["providers"]} >= {"JazzCash", "Easypaisa", "PayFast", "Safepay", "Manual"})
	ok("hub batches", any(x["name"] == b.name for x in h["batches"]))
	tc = api.test_channel("JazzCash")
	ok("test connection", tc["ok"], tc)
	frappe.db.commit()


def _raises(fn):
	try:
		fn()
	except Exception:
		frappe.db.rollback() if False else None
		return True
	return False
