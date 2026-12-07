"""HTTP checks: python http_check.py http://site:8000 admin-password"""

import json
import sys

import requests

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://test.local:8000"
PWD = sys.argv[2] if len(sys.argv) > 2 else "admin"
R = []


def ok(n, c, i=""):
	c = bool(c)
	R.append(c)
	print(("PASS " if c else "FAIL ") + n + ("" if c else f" -> {str(i)[:300]}"))


def session(user, pwd):
	s = requests.Session()
	s.trust_env = False
	assert s.post(f"{BASE}/api/method/login", json={"usr": user, "pwd": pwd}).ok
	html = s.get(f"{BASE}/app").text
	s.headers["X-Frappe-CSRF-Token"] = html.split('csrf_token = "')[1].split('"')[0]
	return s


a = session("Administrator", PWD)
call = lambda s, m, **kw: s.post(f"{BASE}/api/method/fibersoft_pay.api.{m}", data=kw)
r = call(a, "quick_link", amount=1500, party_name="HTTP Buyer", description="HTTP test order", contact_mobile="03001234567", allow_partial=1)
ok("quick link", r.ok, r.text[:300])
L = r.json()["message"]
ok("share payload", L["url"].startswith("http") and "<svg" in L["qr"] and "wa.me" in L["whatsapp"])
token = L["url"].rsplit("/", 1)[-1]

g = requests.Session()
g.trust_env = False
page = g.get(f"{BASE}/pay/{token}")
ok("pay page for guests", page.status_code == 200 and "Secure payment" in page.text and "</html>" in page.text, page.status_code)
ok("pay page has no system branding", all(w not in page.text for w in ("ERPNext", "Frappe", "frappe-web")))
csrf = page.text.split('const TOKEN = ')[1].split(", CSRF = ")[1].split(";")[0].strip('"')
info = g.get(f"{BASE}/api/method/fibersoft_pay.public.info", params={"token": token}).json()["message"]
ok("guest info", info["link"]["due"] == 1500 and info["channels"])
ok("guest info hides secrets", all(k not in json.dumps(info) for k in ("api_password", "secret_key", "pfsecret", "sfsecret", "salt123")))
manual = next((c["name"] for c in info["channels"] if c["provider"] == "Manual"), None)
pr = g.post(f"{BASE}/api/method/fibersoft_pay.public.proof", data={"token": token, "channel": manual, "amount": 500, "reference": "HTTP-TID-" + token[:6], "payer_name": "Guest"},
	files={"file": ("receipt.png", b"\x89PNG\r\n\x1a\n" + b"0" * 100, "image/png")}, headers={"X-Frappe-CSRF-Token": csrf})
ok("guest uploads receipt", pr.ok and pr.json()["message"]["status"] == "Awaiting Verification", pr.text[:300])
bad = g.post(f"{BASE}/api/method/fibersoft_pay.public.proof", data={"token": token, "channel": manual, "reference": "X"}, files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers={"X-Frappe-CSRF-Token": csrf})
ok("bad file type refused", not bad.ok)
st = g.post(f"{BASE}/api/method/fibersoft_pay.public.start", data={"token": "invalid", "channel": "JazzCash"}, headers={"X-Frappe-CSRF-Token": csrf})
ok("invalid token refused", not st.ok)
h = call(a, "hub", days=30)
ok("hub", h.ok and h.json()["message"]["kpi"]["pending_proofs"] >= 1)
pid = next(p["name"] for p in h.json()["message"]["proofs"] if p["proof_reference"] == "HTTP-TID-" + token[:6])
v = call(a, "verify_proof", txn=pid, approve=1)
ok("approve over http", v.ok and v.json()["message"]["status"] == "Success", v.text[:300])
info = g.get(f"{BASE}/api/method/fibersoft_pay.public.info", params={"token": token}).json()["message"]
ok("link updated to part paid", info["link"]["status"] == "Partly Paid" and info["link"]["due"] == 1000)
ok("hub page", a.get(f"{BASE}/app/payments-hub").status_code == 200)
ok("desk script served", "Request payment" in a.get(f"{BASE}/assets/fibersoft_pay/js/fibersoft_pay.js").text)
back = g.get(f"{BASE}/api/method/fibersoft_pay.public.back", params={"txn": "nope"}, allow_redirects=False)
ok("unknown return redirects safely", back.status_code in (301, 302, 303))
ok("guest cannot use desk api", g.post(f"{BASE}/api/method/fibersoft_pay.api.hub").status_code in (401, 403))
ok("guest cannot approve", g.post(f"{BASE}/api/method/fibersoft_pay.api.verify_proof", data={"txn": pid}).status_code in (401, 403))
print(f"\nRESULT: {sum(R)}/{len(R)} passed")
