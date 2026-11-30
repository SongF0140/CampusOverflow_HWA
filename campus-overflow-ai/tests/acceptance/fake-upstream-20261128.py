from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path.endswith("/status503"):
            body = b'{"code":503,"data":null,"message":"upstream internal http://private:9000 secret=hidden"}'
            self.send_response(503)
            self.send_header("Content-Type", "application/json")
        elif self.path.endswith("/nonjson"):
            body = b"<html>traceback private-host secret=hidden</html>"
            self.send_response(500)
            self.send_header("Content-Type", "text/html")
        else:
            body = b"upstream plain text"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        return


HTTPServer(("127.0.0.1", 8013), Handler).serve_forever()
