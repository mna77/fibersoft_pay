"""Account details + proof: UPaisa, Raast ID / QR, bank transfer, personal wallets, SadaPay, NayaPay..."""

from fibersoft_pay.providers.base import PENDING, Provider, Result


class Manual(Provider):
	name = "Manual"
	methods = ("manual",)

	def start(self, txn, ctx):
		return Result(status=PENDING, message="Send the payment and upload your receipt", manual=True)

	def test_connection(self):
		ok = bool(self.ch.account_no or self.ch.qr_image)
		return Result(status="success" if ok else "failed", message="Account details are set" if ok else "Add the account number or a QR image")
