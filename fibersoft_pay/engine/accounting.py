"""Book successful payments and payouts."""

import frappe
from frappe import _
from frappe.utils import flt, nowdate

from fibersoft_pay.engine.common import has_erp, settings

PE_DOCTYPES = ("Sales Invoice", "Sales Order", "Purchase Invoice", "Purchase Order", "Expense Claim", "Fees", "Dunning")


def payment_entry_for_txn(txn):
	"""Receive: Payment Entry against the linked document (fees as a deduction)."""
	if not has_erp() or not frappe.db.get_single_value("Pay Settings", "auto_payment_entry"):
		return None
	link = frappe.get_doc("Pay Link", txn.pay_link)
	ch = frappe.get_doc("Pay Channel", txn.channel)
	if link.reference_doctype in PE_DOCTYPES and link.reference_name:
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		ref = frappe.get_doc(link.reference_doctype, link.reference_name)
		if ref.docstatus != 1:
			return None
		pe = get_payment_entry(link.reference_doctype, link.reference_name, party_amount=flt(txn.amount))
	elif link.party_type == "Customer" and link.party:
		pe = frappe.new_doc("Payment Entry")
		pe.update({"payment_type": "Receive", "party_type": "Customer", "party": link.party, "company": link.company or frappe.defaults.get_global_default("company"),
			"paid_amount": flt(txn.amount), "received_amount": flt(txn.amount)})
		pe.setup_party_account_field()
		pe.set_missing_values()
	else:
		return None
	if ch.mode_of_payment:
		pe.mode_of_payment = ch.mode_of_payment
	if ch.paid_to_account:
		pe.paid_to = ch.paid_to_account
		pe.paid_to_account_currency = frappe.db.get_value("Account", ch.paid_to_account, "account_currency")
	pe.reference_no = (txn.provider_ref or txn.txn_ref)[:140]
	pe.reference_date = nowdate()
	pe.remarks = _("Received via {0} ({1}). Ref {2}").format(ch.display_label or ch.channel_name, txn.method or ch.provider, txn.provider_ref or txn.txn_ref)
	fee = flt(txn.fee) if ch.fee_account else 0
	# customer paid the full amount (allocated to the invoice); the platform kept its fee; the bank/wallet got the rest
	pe.paid_amount = pe.received_amount = flt(txn.amount) - fee
	for ref in pe.get("references") or []:
		ref.allocated_amount = min(flt(ref.outstanding_amount), flt(txn.amount)) if flt(ref.outstanding_amount) else flt(txn.amount)
	if fee:
		pe.append("deductions", {"account": ch.fee_account, "cost_center": ch.cost_center or frappe.get_cached_value("Company", pe.company, "cost_center"), "amount": fee})
	pe.flags.ignore_permissions = True
	pe.setup_party_account_field() if hasattr(pe, "setup_party_account_field") else None
	pe.set_amounts() if hasattr(pe, "set_amounts") else None
	pe.insert()
	pe.submit()
	return pe.name


def payment_entry_for_payout(batch, item):
	"""Pay: Payment Entry against Purchase Invoice / Expense Claim, or a Journal Entry for salary slips."""
	if not has_erp():
		return None
	if item.reference_doctype in ("Purchase Invoice", "Purchase Order", "Expense Claim") and item.reference_name:
		from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

		pe = get_payment_entry(item.reference_doctype, item.reference_name, party_amount=flt(item.amount))
	elif item.party_type in ("Supplier", "Employee", "Customer") and item.party:
		pe = frappe.new_doc("Payment Entry")
		pe.update({"payment_type": "Pay", "party_type": item.party_type, "party": item.party, "company": batch.company, "paid_amount": flt(item.amount), "received_amount": flt(item.amount)})
		pe.setup_party_account_field()
		pe.set_missing_values()
	elif item.reference_doctype == "Salary Slip" and item.reference_name:
		return journal_for_salary(batch, item)
	else:
		return None
	if batch.paid_from_account:
		pe.paid_from = batch.paid_from_account
		pe.paid_from_account_currency = frappe.db.get_value("Account", batch.paid_from_account, "account_currency")
	if batch.mode_of_payment:
		pe.mode_of_payment = batch.mode_of_payment
	pe.reference_no = (item.provider_ref or batch.name)[:140]
	pe.reference_date = nowdate()
	pe.paid_amount = pe.received_amount = flt(item.amount)
	pe.remarks = _("Paid via {0} to {1} {2}. Batch {3}").format(item.method, item.beneficiary_name, item.account_no, batch.name)
	pe.flags.ignore_permissions = True
	pe.insert()
	pe.submit()
	return pe.name


def journal_for_salary(batch, item):
	slip = frappe.get_doc("Salary Slip", item.reference_name)
	payable = frappe.get_cached_value("Company", batch.company, "default_payroll_payable_account")
	if not (payable and batch.paid_from_account):
		return None
	je = frappe.new_doc("Journal Entry")
	je.update({"voucher_type": "Bank Entry", "company": batch.company, "posting_date": nowdate(), "cheque_no": (item.provider_ref or batch.name)[:140], "cheque_date": nowdate(),
		"user_remark": _("Salary {0} paid via {1}").format(slip.name, item.method)})
	je.append("accounts", {"account": payable, "party_type": "Employee", "party": slip.employee, "debit_in_account_currency": flt(item.amount)})
	je.append("accounts", {"account": batch.paid_from_account, "credit_in_account_currency": flt(item.amount)})
	je.flags.ignore_permissions = True
	je.insert()
	je.submit()
	return je.name
