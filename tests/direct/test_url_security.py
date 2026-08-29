import json

import pytest

from conftest import AFTER_URL, BEFORE_URL, make_case


INVALID_URLS = [
    "http://example.com/x.json",
    "https://user:pass@example.com/x.json",
    "https://example.com/x.json?x=1",
    "https://example.com/x.json#part",
    "https://example.com:443/x.json",
    "https://example.com:8443/x.json",
    "https://example.com:/x.json",
    "https://localhost/x.json",
    "https://example.com.localhost/x.json",
    "https://example.local/x.json",
    "https://example.internal/x.json",
    "https://example.lan/x.json",
    "https://example.invalid/x.json",
    "https://example.test/x.json",
    "https://192.0.2.1/x.json",
    "https://127.1/x.json",
    "https://127.0.1/x.json",
    "https://[2001:db8::1]/x.json",
    "https://2130706433/x.json",
    "https://0x7f000001/x.json",
    "https://éxample.com/x.json",
    "https://xn--xample-9ua.com/x.json",
    "https://example.com/x%2.json",
    "https://example.com/x%FF.json",
    "https://example.com\\x.json",
    "https://example.com/x.json ",
    "https://example.com/a/%2e%2e/x.bin",
    "https://example.com/x.pdf",
    "https://example.com/x.html",
]


@pytest.mark.parametrize("bad_url", INVALID_URLS)
@pytest.mark.parametrize("side", ["before", "after"])
def test_url_security_in_both_snapshot_positions(changeproof, direct_vm, direct_alice, bad_url, side):
    direct_vm.sender = direct_alice
    value = make_case()
    value[side]["source_url"] = bad_url
    with direct_vm.expect_revert("INVALID_URL"):
        changeproof.create_case(json.dumps(value))


def test_case_url_normalizes_mixed_case_trailing_dot_and_dot_segments(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    value = make_case(
        before={"label": "before", "source_url": "https://BEFORE.Example./a/../v1.json"},
        after={"label": "after", "source_url": "https://AFTER.Example./v2.json"},
    )
    case_id = changeproof.create_case(json.dumps(value))
    assert changeproof.get_snapshot(case_id, "BEFORE")["source_url"] == BEFORE_URL
    assert changeproof.get_snapshot(case_id, "AFTER")["source_url"] == AFTER_URL


def test_non_public_and_malformed_hosts_rejected(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    for host in ("example", "-bad.example", "bad-.example", "bad_example.com", "a..example.com"):
        value = make_case(before={"label": "before", "source_url": "https://" + host + "/x.json"})
        with direct_vm.expect_revert("INVALID_URL"):
            changeproof.create_case(json.dumps(value))
