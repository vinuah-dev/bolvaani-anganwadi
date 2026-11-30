"""Run the stdlib request handler as a WSGI app (used for serverless hosting such as Vercel).

The handler from server.py is fed one raw HTTP request from memory and its raw response is parsed
back into WSGI status, headers and body, so local, Docker and serverless runs share one code path."""
import io


class _Conn:
    """Just enough of a socket for StreamRequestHandler: makefile() for reading, sendall() for writing."""

    def __init__(self, raw):
        self._raw = raw
        self.out = bytearray()

    def makefile(self, mode, *args, **kwargs):
        return io.BytesIO(self._raw)

    def sendall(self, data):
        self.out += data


def make_app(handler_cls):
    def app(environ, start_response):
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO", "/") or "/"
        if environ.get("QUERY_STRING"):
            path += "?" + environ["QUERY_STRING"]
        length = int(environ.get("CONTENT_LENGTH") or 0)
        body = environ["wsgi.input"].read(length) if length else b""
        headers = [f"{k[5:].replace('_', '-').title()}: {v}" for k, v in environ.items() if k.startswith("HTTP_")]
        if environ.get("CONTENT_TYPE"):
            headers.append(f"Content-Type: {environ['CONTENT_TYPE']}")
        headers.append(f"Content-Length: {len(body)}")
        raw = (f"{method} {path} HTTP/1.0\r\n" + "\r\n".join(headers) + "\r\n\r\n").encode("latin-1") + body

        conn = _Conn(raw)
        handler_cls(conn, (environ.get("REMOTE_ADDR", "0.0.0.0"), 0), None)

        head, _, payload = bytes(conn.out).partition(b"\r\n\r\n")
        lines = head.decode("latin-1").split("\r\n")
        status = lines[0].split(" ", 1)[1] if lines and " " in lines[0] else "500 Internal Server Error"
        out_headers = [tuple(x.split(": ", 1)) for x in lines[1:] if ": " in x
                       and x.split(": ", 1)[0].lower() not in ("server", "date", "connection")]
        start_response(status, out_headers)
        return [payload]

    return app
