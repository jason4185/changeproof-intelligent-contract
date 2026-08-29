from types import SimpleNamespace

import pytest

from conftest import load_contract_module


def test_url_normalization_pure_rules():
    module = load_contract_module()
    assert module._normalize_url("https://BEFORE.Example./a/../v1.JSON") == "https://before.example/v1.JSON"
    for value in (
        "http://example.com/x.json",
        "https://example.com/x.json?",
        "https://example.com/x.json#",
        "https://example.com:/x.json",
        "https://example.com:443/x.json",
        "https://localhost/x.json",
        "https://127.0.0.1/x.json",
        "https://0x7f000001/x.json",
        "https://example.com/x%2.json",
        "https://example.com/x%FF.json",
        "https://example.com\\x.json",
        "https://example.com/x.pdf",
    ):
        with pytest.raises(Exception):
            module._normalize_url(value)


def test_timestamp_is_utc_and_fractionally_strict():
    module = load_contract_module()
    base = module._timestamp("2024-02-29T12:34:56Z")
    assert module._timestamp("2024-02-29T12:34:56+00:00") == base
    assert module._timestamp("2024-02-29T12:34:56.987654Z") == base
    for value in (
        "2024-02-29T12:34:56.Z",
        "2024-02-29T12:34:56.abcZ",
        "2023-02-29T12:34:56Z",
        "2024-02-29T12:34:56+01:00",
    ):
        with pytest.raises(Exception):
            module._timestamp(value)


def test_fetch_classification_pure_rules_without_network():
    module = load_contract_module()
    url = "https://source.example/v1.json"

    class Web:
        def __init__(self, response=None, error=False):
            self.response = response
            self.error = error

        def get(self, _url, headers=None):
            assert headers["Accept-Encoding"] == "identity"
            if self.error:
                raise RuntimeError("provider")
            return self.response

    def install(response=None, error=False):
        module.gl = SimpleNamespace(nondet=SimpleNamespace(web=Web(response, error)))

    install(SimpleNamespace(status=200, headers={"Content-Type": b"application/json"}, body=b"A  B"))
    observation, text = module._fetch("BEFORE", 0, url)
    assert observation["status_class"] == "OK" and observation["available"] is True and text == "A B"
    install(SimpleNamespace(status=301, headers={}, body=b"redirect"))
    assert module._fetch("BEFORE", 0, url)[0]["redirect_blocked"] is True
    install(SimpleNamespace(status=500, headers={}, body=b"down"))
    assert module._fetch("BEFORE", 0, url)[0]["status_class"] == "TRANSIENT"
    install(SimpleNamespace(status=200, headers={"Content-Type": b"image/svg+xml"}, body=b"svg"))
    assert module._fetch("BEFORE", 0, url)[0]["status_class"] == "REJECTED_MEDIA"
    install(SimpleNamespace(status=200, headers={"Content-Type": b"text/plain"}, body=b"\xff"))
    assert module._fetch("BEFORE", 0, url)[0]["status_class"] == "INVALID_UTF8"
    install(SimpleNamespace(status=200, headers={"Content-Type": b"text/plain"}, body=b""))
    assert module._fetch("BEFORE", 0, url)[0]["status_class"] == "EMPTY_TEXT"
    install(SimpleNamespace(status=200, headers={"Content-Type": b"text/plain"}, body=b"a" * (module.MAX_SOURCE_BYTES + 1)))
    assert module._fetch("BEFORE", 0, url)[0]["status_class"] == "OVERSIZED_BODY"
    install(SimpleNamespace(status=200, headers={"Content-Type": b"text/plain"}, body=b"a" * (module.MAX_SOURCE_TEXT + 1)))
    assert module._fetch("BEFORE", 0, url)[0]["status_class"] == "OVERSIZED_TEXT"
    install(SimpleNamespace(status=200, headers={"Content-Type": b"text/plain"}, body=b"a\x00b"))
    assert module._fetch("BEFORE", 0, url)[0]["status_class"] == "INVALID_TEXT"
    install(SimpleNamespace(status=200, headers={"Content-Type": b"application/vnd.example+json; charset=utf-8"}, body=b"a"))
    assert module._fetch("BEFORE", 0, url)[0]["available"] is True
    install(error=True)
    assert module._fetch("BEFORE", 0, url)[0]["status_class"] == "TRANSIENT"
