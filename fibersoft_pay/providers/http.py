"""Outgoing HTTP with a swappable transport (tests replace it with a fake)."""

import json

import requests

TIMEOUT = 45


class GatewayError(Exception):
	def __init__(self, message, status=None, raw=None):
		super().__init__(message)
		self.status = status
		self.raw = raw


def _transport(method, url, **kw):
	kw.setdefault("timeout", TIMEOUT)
	return requests.request(method, url, **kw)


transport = _transport


def call(method, url, **kw):
	try:
		r = transport(method, url, **kw)
	except requests.RequestException as e:
		raise GatewayError(f"Could not reach the payment platform: {e.__class__.__name__}") from e
	return r


def j(r):
	try:
		return r.json()
	except ValueError:
		try:
			return json.loads(r.text)
		except Exception:
			return {"_text": (r.text or "")[:2000]}
