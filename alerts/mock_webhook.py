"""Local Slack-like webhook for the offline demo and tests (never talks to the network)."""


class MockWebhook:
    """Local Slack-like webhook (thread, port 0). Records JSON bodies; `status`/`redirect_to`/`delay` (seconds before replying) configurable."""

    def __init__(self):
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        self.status = 200
        self.redirect_to = None
        self.delay = 0.0
        self.received = []  # parsed JSON bodies
        self.paths = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.paths.append(self.path)
                if outer.delay:
                    import time

                    time.sleep(outer.delay)
                try:
                    outer.received.append(json.loads(body))
                except ValueError:
                    outer.received.append(body)
                if outer.redirect_to:
                    self.send_response(302)
                    self.send_header("Location", outer.redirect_to)
                else:
                    self.send_response(outer.status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/services/T000/B000/XXXXabcd"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
