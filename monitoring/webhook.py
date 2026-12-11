"""Receive Alertmanager notifications inside the monitoring network."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class AlertHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/alerts":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024 * 1024:
                self.send_error(413)
                return
            event = json.loads(self.rfile.read(length))
            alerts = event["alerts"]
            message = {
                "receiver": event["receiver"],
                "status": event["status"],
                "alerts": [alert["labels"]["alertname"] for alert in alerts],
            }
        except (ValueError, KeyError, TypeError):
            self.send_error(400)
            return
        print(json.dumps(message), flush=True)
        self.send_response(204)
        self.end_headers()


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), AlertHandler).serve_forever()
