app_name = "fibersoft_pay"
app_title = "Fibersoft Pay"
app_publisher = "Fibersoft"
app_description = "Digital payments: JazzCash, Easypaisa, UPaisa, Raast, cards — receive and pay out"
app_email = "info@fibersoft.online"
app_license = "mit"
app_icon = "octicon octicon-credit-card"
app_color = "#0f766e"

required_apps = ["frappe"]

app_include_js = "/assets/fibersoft_pay/js/fibersoft_pay.js"
app_include_css = "/assets/fibersoft_pay/css/fibersoft_pay.css"

extend_bootinfo = "fibersoft_pay.api.boot"

website_route_rules = [{"from_route": "/pay/<token>", "to_route": "pay"}]

doc_events = {
	"Sales Invoice": {"on_submit": "fibersoft_pay.engine.links.on_submit_auto"},
	"Sales Order": {"on_submit": "fibersoft_pay.engine.links.on_submit_auto"},
}

scheduler_events = {
	"cron": {"*/5 * * * *": ["fibersoft_pay.tasks.every_five_minutes"]},
	"daily": ["fibersoft_pay.tasks.daily"],
}

jinja = {"methods": ["fibersoft_pay.jinja.pay_link_url", "fibersoft_pay.jinja.pay_qr"]}

after_install = "fibersoft_pay.install.after_install"
after_migrate = "fibersoft_pay.install.after_migrate"
