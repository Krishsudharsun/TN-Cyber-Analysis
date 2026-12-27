"""A harmless fake scam page for demos. Run:  python samples/demo_site.py
Start the app with CP_ALLOW_HOSTS=127.0.0.1:8765 so this one local page may be visited.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<!doctype html><html lang="en"><head><title>Demo Quick Profit (test page)</title></head>
<body style="font-family:sans-serif;max-width:640px;margin:40px auto">
<p><b>Test page. Not a real website.</b></p>
<h1>Double your money in 7 days</h1><p>Guaranteed returns. Limited offer.</p>
<form><h3>Register</h3><input placeholder="Mobile" name="mobile">
<input type="password" name="password"><input type="password" name="confirm"></form>
<form><h3>Deposit</h3><input name="upi_id" placeholder="UPI ID"><input name="amount" placeholder="Amount"></form>
<p>Pay to payee.demo@ybl. Help: support@example.org</p></body></html>"""


changed = False


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        global changed
        # Open http://127.0.0.1:8765/_change to swap the payee, to demonstrate a monitoring alert.
        if self.path == "/_change":
            changed = not changed
        page = PAGE.replace(b"payee.demo@ybl", b"newpayee.demo@okaxis") if changed else PAGE
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(page)


ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
