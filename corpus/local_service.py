import json
from contextlib import closing
from http.client import HTTPConnection, HTTPException


class LocalServiceHTTPError(OSError):
    def __init__(self, port, status):
        super().__init__(f"Local service on port {port} returned HTTP {status}.")
        self.status = status


def request_json(port, path, method="GET", body=None, timeout=20, *, host="127.0.0.1"):
    data, content_type = None, "application/json"
    if isinstance(body, bytes):
        data, content_type = body, "application/x-ndjson"
    elif body is not None:
        data = json.dumps(body).encode()

    with closing(HTTPConnection(host, port, timeout=timeout)) as connection:
        try:
            connection.request(method, path, data, {"Content-Type": content_type})
            with connection.getresponse() as response:
                if not 200 <= response.status < 300:
                    raise LocalServiceHTTPError(port, response.status)
                return json.load(response)
        except (HTTPException, ValueError) as error:
            raise OSError(f"Local service on port {port} returned an invalid response.") from error
