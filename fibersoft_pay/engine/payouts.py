"""Pay suppliers, employees and others: build a batch, approve (maker-checker), send, book."""

import csv
import io

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime, nowdate

from fibersoft_pay.engine import accounting
from fibersoft_pay.engine.common import has_erp, settings
from fibersoft_pay.providers import get_provider
from fibersoft_pay.providers.base import FAILED, SUCCESS


def beneficiary(party_type, party):
	b = frappe.get_all("Pay Beneficiary", filters={"party_type": party_type, "party": party}, fields=["name", "beneficiary_name", "method", "account_no", "bank_name", "cnic"],
		order_by="is_default desc, modified desc", limit=1)
	return b[0] if b else None


def candidates(source, company, upto=None):
	"""Things waiting to be paid."""
	out = []
	if source == "Purchase Invoice" and frappe.db.exists("DocType", "Purchase Invoice"):
		f = {"docstatus": 1, "company": company, "outstanding_amount": [">", 0]}
		if upto:
			f["due_date"] = ["<=", upto]
		for r in frappe.get_all("Purchase Invoice", filters=f, fields=["name", "supplier", "supplier_name", "outstanding_amount", "due_date"], order_by="due_date asc", limit=500):
			out.append({"party_type": "Supplier", "party": r.supplier, "name_": r.supplier_name, "amount": r.outstanding_amount, "reference_doctype": "Purchase Invoice", "reference_name": r.name, "due": str(r.due_date or "")})
	elif source == "Expense Claim" and frappe.db.exists("DocType", "Expense Claim"):
		for r in frappe.get_all("Expense Claim", filters={"docstatus": 1, "company": company, "approval_status": "Approved", "status": ["in", ["Unpaid", "Submitted"]]},
				fields=["name", "employee", "employee_name", "grand_total", "total_amount_reimbursed", "posting_date"], limit=500):
			amt = flt(r.grand_total) - flt(r.total_amount_reimbursed)
			if amt > 0:
				out.append({"party_type": "Employee", "party": r.employee, "name_": r.employee_name, "amount": amt, "reference_doctype": "Expense Claim", "reference_name": r.name, "due": str(r.posting_date)})
	elif source == "Salary Slip" and frappe.db.exists("DocType", "Salary Slip"):
		f = {"docstatus": 1, "company": company}
		if upto:
			f["end_date"] = ["<=", upto]
		paid = set(frappe.get_all("Payout Item", filters={"reference_doctype": "Salary Slip", "status": "Paid"}, pluck="reference_name"))
		for r in frappe.get_all("Salary Slip", filters=f, fields=["name", "employee", "employee_name", "net_pay", "end_date"], order_by="end_date desc", limit=1000):
			if r.name not in paid and flt(r.net_pay) > 0:
				out.append({"party_type": "Employee", "party": r.employee, "name_": r.employee_name, "amount": r.net_pay, "reference_doctype": "Salary Slip", "reference_name": r.name, "due": str(r.end_date)})
	in_batches = set(frappe.db.sql("""select i.reference_name from `tabPayout Item` i join `tabPayout Batch` b on b.name = i.parent
		where b.status in ('Draft','Pending Approval','Approved','Processing') and i.status='Pending'""", pluck=True))
	for o in out:
		b = beneficiary(o["party_type"], o["party"])
		o["beneficiary"] = b.name if b else None
		o["method"] = b.method if b else None
		o["account_no"] = b.account_no if b else None
		o["in_batch"] = o["reference_name"] in in_batches
	return out


def add_items(batch, rows):
	for r in rows:
		b = beneficiary(r.get("party_type"), r.get("party")) if r.get("party") else None
		batch.append("items", {"party_type": r.get("party_type"), "party": r.get("party"), "beneficiary": b.name if b else r.get("beneficiary"),
			"beneficiary_name": (b.beneficiary_name if b else None) or r.get("name_") or r.get("beneficiary_name") or r.get("party"),
			"method": (b.method if b else None) or r.get("method"), "account_no": (b.account_no if b else None) or r.get("account_no"),
			"amount": flt(r.get("amount")), "reference_doctype": r.get("reference_doctype"), "reference_name": r.get("reference_name"), "status": "Pending"})


def is_manager(user=None):
	roles = frappe.get_roles(user or frappe.session.user)
	return (user or frappe.session.user) == "Administrator" or "Payments Manager" in roles or "System Manager" in roles


def submit_for_approval(batch):
	batch = frappe.get_doc("Payout Batch", batch) if isinstance(batch, str) else batch
	if batch.status not in ("Draft", "Rejected"):
		frappe.throw(_("Only drafts can be sent for approval."))
	problems = [f"{i.idx}: {i.beneficiary_name or i.party}" for i in batch.items if not (i.account_no and i.method) or flt(i.amount) <= 0]
	if problems:
		frappe.throw(_("Add wallet/account details and amounts for rows {0}").format(", ".join(problems)))
	if not batch.items:
		frappe.throw(_("Add at least one payment."))
	batch.status = "Pending Approval"
	batch.submitted_by = frappe.session.user
	batch.save()
	from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification

	managers = [u for u in frappe.get_all("Has Role", filters={"role": "Payments Manager", "parenttype": "User"}, pluck="parent") if u != frappe.session.user]
	if managers:
		enqueue_create_notification(list(set(managers)), {"type": "Alert", "document_type": "Payout Batch", "document_name": batch.name,
			"subject": _("Payout {0} for {1} needs approval").format(batch.name, frappe.utils.fmt_money(batch.total_amount, currency="PKR")), "from_user": frappe.session.user})
	return batch.status


def approve(batch, approve=True, reason=None):
	batch = frappe.get_doc("Payout Batch", batch) if isinstance(batch, str) else batch
	if batch.status != "Pending Approval":
		frappe.throw(_("This batch is not waiting for approval."))
	if not is_manager():
		frappe.throw(_("Only a Payments Manager can approve payouts."), frappe.PermissionError)
	if cint(settings().maker_checker) and batch.submitted_by == frappe.session.user and frappe.session.user != "Administrator":
		frappe.throw(_("You created this batch. Another manager must approve it."), frappe.PermissionError)
	if approve:
		batch.status = "Approved"
		batch.approved_by = frappe.session.user
		batch.approved_on = now_datetime()
	else:
		batch.status = "Rejected"
		batch.remarks = ((batch.remarks or "") + f"\n{_('Rejected')}: {reason or ''}").strip()
	batch.save()
	return batch.status


def execute_api(batch):
	"""Send each pending row through the payout API channel."""
	batch = frappe.get_doc("Payout Batch", batch) if isinstance(batch, str) else batch
	if batch.status not in ("Approved", "Processing", "Partly Completed"):
		frappe.throw(_("Approve the batch first."))
	if not batch.channel:
		frappe.throw(_("Choose a payout channel, or download the bulk file instead."))
	provider = get_provider(batch.channel)
	batch.db_set("status", "Processing")
	for it in batch.items:
		if it.status != "Pending":
			continue
		ben = frappe.db.get_value("Pay Beneficiary", it.beneficiary, ["bank_name", "cnic"], as_dict=True) if it.beneficiary else frappe._dict()
		ctx = frappe._dict(reference=f"{batch.name}-{it.idx}", bank_name=(ben or {}).get("bank_name"), cnic=(ben or {}).get("cnic"), narration=f"{it.reference_doctype or ''} {it.reference_name or ''}".strip())
		try:
			res = provider.payout(it, ctx)
		except Exception as e:
			res = frappe._dict(status=FAILED, message=str(e))
		if res.status == SUCCESS:
			mark_paid(batch, it, res.get("provider_ref") or ctx.reference, commit=False)
		elif res.status == FAILED:
			frappe.db.set_value("Payout Item", it.name, {"status": "Failed", "error": (res.message or "")[:500]})
		else:
			frappe.db.set_value("Payout Item", it.name, {"provider_ref": res.get("provider_ref"), "error": _("Pending at the platform")})
		frappe.db.commit()
	return update_totals(batch.name)


def mark_paid(batch, item, ref=None, commit=True):
	batch = frappe.get_doc("Payout Batch", batch) if isinstance(batch, str) else batch
	if isinstance(item, str):
		item = next(i for i in batch.items if i.name == item)
	if item.status == "Paid":
		return
	if batch.status not in ("Approved", "Processing", "Partly Completed"):
		frappe.throw(_("Approve the batch first."))
	item.provider_ref = ref or item.provider_ref
	vals = {"status": "Paid", "provider_ref": item.provider_ref, "error": None}
	try:
		entry = accounting.payment_entry_for_payout(batch, item)
		if entry:
			vals["payment_entry"] = entry
	except Exception as e:
		frappe.log_error(title=f"Payout entry {batch.name} row {item.idx}")
		vals["error"] = _("Paid. Accounting entry failed: {0}").format(str(e)[:200])
	frappe.db.set_value("Payout Item", item.name, vals)
	if commit:
		update_totals(batch.name)


def update_totals(name):
	items = frappe.get_all("Payout Item", filters={"parent": name, "parenttype": "Payout Batch"}, fields=["status", "amount"])
	paid = [i for i in items if i.status == "Paid"]
	open_ = [i for i in items if i.status == "Pending"]
	status = frappe.db.get_value("Payout Batch", name, "status")
	if items and not open_:
		status = "Completed" if len(paid) == len([i for i in items if i.status != "Skipped"]) else "Partly Completed"
	elif paid:
		status = "Partly Completed"
	frappe.db.set_value("Payout Batch", name, {"paid_amount": sum(flt(i.amount) for i in paid), "paid_count": len(paid), "status": status})
	frappe.db.commit()
	return status


def bulk_file(batch):
	batch = frappe.get_doc("Payout Batch", batch) if isinstance(batch, str) else batch
	if batch.status not in ("Approved", "Processing", "Partly Completed", "Completed"):
		frappe.throw(_("Approve the batch first."))
	cols = [c.strip() for c in (settings().bulk_file_columns or "beneficiary_name,method,account_no,amount,reference_name").split(",") if c.strip()]
	buf = io.StringIO()
	w = csv.writer(buf)
	w.writerow(cols)
	for it in batch.items:
		if it.status != "Pending":
			continue
		ben = frappe.db.get_value("Pay Beneficiary", it.beneficiary, ["bank_name", "cnic"], as_dict=True) if it.beneficiary else {}
		row = {**it.as_dict(), **(ben or {}), "amount": f"{flt(it.amount):.2f}", "batch": batch.name, "row_ref": f"{batch.name}-{it.idx}"}
		w.writerow([row.get(c, "") for c in cols])
	if batch.status == "Approved":
		batch.db_set("status", "Processing")
	return buf.getvalue()


def import_results(batch, content):
	"""Upload the bank/wallet result file: columns row_ref (or reference_name / account_no), status, reference."""
	batch = frappe.get_doc("Payout Batch", batch) if isinstance(batch, str) else batch
	reader = csv.DictReader(io.StringIO(content))
	done = 0
	for r in reader:
		r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
		it = None
		for i in batch.items:
			if r.get("row_ref") == f"{batch.name}-{i.idx}" or (r.get("reference_name") and r.get("reference_name") == i.reference_name) or (r.get("account_no") and r.get("account_no") == i.account_no and abs(flt(r.get("amount") or i.amount) - flt(i.amount)) < 0.01):
				it = i
				break
		if not it or it.status != "Pending":
			continue
		st = (r.get("status") or "paid").lower()
		if st in ("paid", "success", "successful", "completed", "done"):
			mark_paid(batch, it, r.get("reference") or r.get("tid") or r.get("transaction_id"), commit=False)
			done += 1
		elif st in ("failed", "rejected", "error"):
			frappe.db.set_value("Payout Item", it.name, {"status": "Failed", "error": r.get("message") or r.get("reason") or "Failed"})
	update_totals(batch.name)
	return done
