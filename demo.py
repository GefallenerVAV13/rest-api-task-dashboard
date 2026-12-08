"""Демонстрация по HTTP. Сначала запустите сервер командой из README."""
import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

BASE = "http://127.0.0.1:8000"
opener = build_opener(ProxyHandler({}))


def send(method, path, expected, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        response = opener.open(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        body = response.read()
        print(f"{method:6} {path:12} -> {response.status}")
        assert response.status == expected, body.decode()
        return response.headers, json.loads(body) if body else None


if __name__ == "__main__":
    send("POST", "/tasks", 422, {"title": "   "})
    headers, created = send("POST", "/tasks", 201, {"title": "Изучить REST"})
    path = headers["Location"]
    assert created["done"] is False
    assert send("GET", path, 200)[1] == created
    assert send("PATCH", path, 200, {"done": True})[1]["done"] is True
    assert send("DELETE", path, 204)[1] is None
    send("DELETE", path, 404)
    send("GET", path, 404)
    print("Сценарий пройден.")
