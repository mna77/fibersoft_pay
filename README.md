# Fibersoft Pay

Digital payments for Fibersoft ERP. Collect money from customers and pay suppliers, employees and expenses through JazzCash, Easypaisa, UPaisa, Raast, bank transfer and card gateways, from one place.

## What it does

**Receive money**
- **Request payment** button (under *Create*) on Sales Invoice, Sales Order, Quotation and POS Invoice. It makes a secure pay link with a QR code that you can send on WhatsApp or email, or copy.
- **Mobile-first pay page** (`/pay/<token>`) carrying your brand. The customer picks:
  - JazzCash wallet or card (the customer approves on their phone)
  - Easypaisa wallet or shop voucher
  - PayFast (card, bank account or Raast)
  - Safepay (card)
  - UPaisa, Raast ID/QR or bank transfer: account details with copy buttons, a QR code and a receipt upload
- **Automatic posting.** Once the platform confirms a payment, a Payment Entry is created against the invoice and the gateway fee is booked to a fee account.
- **Partial payments**, link expiry, automatic reminders and an optional link sent automatically when an invoice is submitted.
- **Receipt verification** for manual methods: approve or reject in one click; duplicate transaction IDs are blocked.

**Pay out**
- **New payout wizard.** Pick unpaid Purchase Invoices, Expense Claims or Salary Slips, or add amounts by hand.
- **Saved payment details** (wallet, IBAN, CNIC) on Supplier and Employee, with validation.
- **Maker–checker approval.** The person who prepares a batch cannot approve it, and an optional amount limit applies.
- **Sending a batch:** through a payout API, or by downloading a bulk file for your bank or wallet portal and uploading the results file afterwards. Payment Entries are created automatically.

**Payments Hub** (Digital Payments workspace) has five tabs: Overview (KPIs, daily chart, platform split, latest transactions), Verify receipts, Payment links, Payouts and Channels, with a Test button for each platform.

**Safety rules**
- Nothing is marked paid until the platform confirms it. Signed returns are re-checked with an inquiry call.
- Every response is checked against its signature or hash, and forged or tampered callbacks are rejected.
- Pending payments are re-checked every 5 minutes.

## Install

```bash
cd /cloudclusters/erpnext/frappe-bench
bench get-app https://github.com/mna77/fibersoft_pay
bench --site default install-app fibersoft_pay
bench build --app fibersoft_pay
bench --site default migrate
bench restart
```

To update after pulling changes, run `bench build --app fibersoft_pay && bench --site default migrate && bench restart`.

**Requirements**
- Background workers and the scheduler must be running: `bench --site default enable-scheduler`.
- **Pay Settings → Public Site URL** must be your public **https** address, for example `https://erp.yourcompany.com`. Platforms send customers back to it.
- Roles: **Payments Manager** (setup, approve payouts, verify receipts) and **Payments User** (create links, prepare payouts).

## Platform setup

Open **Digital Payments → Channels**. Seven starter channels are created, all disabled. For each platform you have a merchant account with:

1. Click **Set up**, enter the keys from the merchant portal, and leave **Test Mode** on.
2. Set the **Mode of Payment**, the account money lands in (**Paid To**) and the **Fee account**.
3. Click **Test**. When it reports Connected, make a small test payment, then turn Test Mode off.

| Platform | What you need | Callback / return URL to give the platform |
|---|---|---|
| JazzCash | Merchant ID, Password, Integrity Salt | `https://<site>/api/method/fibersoft_pay.public.back` |
| Easypaisa (Easypay) | Store ID, API username and password, Hash key | `https://<site>/api/method/fibersoft_pay.public.back` |
| PayFast | Merchant ID, Secured Key | Return: `.../fibersoft_pay.public.back` · IPN: `.../fibersoft_pay.public.notify` |
| Safepay | API key, Secret key, Webhook secret | Return: `.../fibersoft_pay.public.back` · Webhook: `.../fibersoft_pay.public.safepay_webhook` |
| UPaisa, Raast, bank | Account title, number or IBAN, bank, optional QR image | none needed; customer uploads proof |
| Payout API | API URL, Public key, Secret key | see below |

**UPaisa and Raast** do not offer a public merchant API. They work in two ways:
- As **Manual** channels: the customer sees your account or Raast details, pays, and uploads a receipt for you to verify.
- **Raast** can also be collected automatically through **PayFast**.

### Payout API format

If your bank or aggregator offers a disbursement API, put a small adapter in front of it that accepts this request.

`POST {API URL}` with these headers:
- `Authorization: Bearer <Public key>`, sent when the Public key field is set
- `X-Fibersoft-Signature: sha256=<HMAC-SHA256 of the body using the Secret key>`

The JSON body:

```json
{"reference": "PO-2026-00001-1", "beneficiary_name": "Supplier name", "method": "JazzCash Wallet",
 "account_no": "03001234567", "bank_name": "", "cnic": "", "amount": 1500, "currency": "PKR", "narration": "..."}
```

It should return `{"status": "success" | "pending" | "failed", "reference": "<provider ref>", "message": "..."}`. Without an API, use **Download bulk file** and **Upload result file** on the batch.

## WhatsApp message

Edit the message in **Pay Settings → WhatsApp template**. Available placeholders: `{party_name}`, `{currency}`, `{amount}`, `{reference_name}`, `{pay_url}`, `{brand}`.

## Tests

Tests run against fake platforms and need `allow_tests` set for the site.

```bash
bench --site <test-site> execute fibersoft_pay.tests.check.run     # 71 functional checks
python apps/fibersoft_pay/fibersoft_pay/tests/http_check.py http://<test-site>:8000 <admin-password>   # 17 HTTP checks
```

Do not run them on a live site; they create invoices and transactions.
