import json

import pytest

from conftest import address_text, case_json, created_case, make_case


def test_valid_basic_case_and_derived_creator(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(case_json())
    record = changeproof.get_case(case_id)
    assert case_id.startswith("change-") and len(case_id) == 71
    assert record["creator"] == address_text(direct_alice)
    assert record["title"] == "Protocol Withdrawal Fee Change"
    assert record["before"] == {"label": "Before update", "source_url": "https://before.example/v1.json"}
    assert record["after"] == {"label": "After update", "source_url": "https://after.example/v2.json"}


@pytest.mark.parametrize(
    "raw",
    [
        json.dumps({"schema_version": "1.1", "title": "x", "subject": "x", "change_claim": "x", "before": {"label": "x", "source_url": "https://a.example/x.json"}, "after": {"label": "x", "source_url": "https://b.example/x.json"}}),
        '{"schema_version":"1.0","title":"x","title":"y","subject":"x","change_claim":"x","before":{"label":"x","source_url":"https://a.example/x.json"},"after":{"label":"x","source_url":"https://b.example/x.json"}}',
        json.dumps({**make_case(), "creator": "0x0000000000000000000000000000000000000001"}),
    ],
)
def test_case_schema_rejects_wrong_version_duplicate_keys_and_spoofed_creator(changeproof, direct_vm, direct_alice, raw):
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("INVALID_CASE"):
        changeproof.create_case(raw)


@pytest.mark.parametrize(
    "field,limit",
    [("title", 160), ("subject", 800), ("change_claim", 2000)],
)
def test_bounded_case_text(changeproof, direct_vm, direct_alice, field, limit):
    direct_vm.sender = direct_alice
    value = make_case(**{field: "x" * (limit + 1)})
    with direct_vm.expect_revert("INVALID_CASE"):
        changeproof.create_case(json.dumps(value))


def test_empty_title_subject_claim_and_labels_rejected(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    for field in ("title", "subject", "change_claim"):
        value = make_case(**{field: " "})
        with direct_vm.expect_revert("INVALID_CASE"):
            changeproof.create_case(json.dumps(value))
    for side in ("before", "after"):
        value = make_case(**{side: {"label": "", "source_url": "https://example.com/x.json" if side == "before" else "https://other.example/x.json"}})
        with direct_vm.expect_revert("INVALID_CASE"):
            changeproof.create_case(json.dumps(value))


def test_nested_shape_and_extra_fields_rejected(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    malformed = make_case(before={"label": "x", "source_url": "https://before.example/x.json", "extra": "no"})
    with direct_vm.expect_revert("INVALID_CASE"):
        changeproof.create_case(json.dumps(malformed))
    malformed = make_case(after="not-an-object")
    with direct_vm.expect_revert("INVALID_CASE"):
        changeproof.create_case(json.dumps(malformed))


def test_duplicate_normalized_urls_rejected(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    value = make_case(before={"label": "x", "source_url": "https://Example.com/./x.json"}, after={"label": "y", "source_url": "https://example.com/x.json"})
    with direct_vm.expect_revert("duplicate normalized"):
        changeproof.create_case(json.dumps(value))


def test_case_inputs_are_immutable_and_get_case_is_a_copy(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(case_json())
    record = changeproof.get_case(case_id)
    original_digest = record["case_digest"]
    record["title"] = "mutated outside state"
    assert changeproof.get_case(case_id)["title"] == "Protocol Withdrawal Fee Change"
    assert changeproof.get_case(case_id)["case_digest"] == original_digest


def test_creator_index_is_one_based(changeproof, direct_vm, direct_alice, direct_bob):
    direct_vm.sender = direct_alice
    first = changeproof.create_case(case_json())
    second = changeproof.create_case(case_json(title="Second case"))
    assert changeproof.get_creator_case_count(address_text(direct_alice)) == 2
    assert changeproof.get_creator_case_id(address_text(direct_alice), 1) == first
    assert changeproof.get_creator_case_id(address_text(direct_alice), 2) == second
    with direct_vm.expect_revert("INVALID_INDEX"):
        changeproof.get_creator_case_id(address_text(direct_alice), 0)
    with direct_vm.expect_revert("INVALID_INDEX"):
        changeproof.get_creator_case_id(address_text(direct_alice), 3)
    assert changeproof.get_creator_case_count(address_text(direct_bob)) == 0


def test_zero_address_is_rejected_and_normal_sender_still_works(changeproof, direct_vm, direct_alice):
    zero = "0x" + "0" * 40
    for call in (
        lambda: changeproof.get_creator_case_count(zero),
        lambda: changeproof.get_creator_case_id(zero, 1),
    ):
        with direct_vm.expect_revert("zero address"):
            call()
    direct_vm.sender = b"\x00" * 20
    with direct_vm.expect_revert("zero address"):
        changeproof.create_case(case_json())
    direct_vm.sender = direct_alice
    assert changeproof.create_case(case_json())


def test_snapshot_views_are_exact_and_uppercase(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(case_json())
    assert changeproof.get_snapshot(case_id, "BEFORE") == {"label": "Before update", "source_url": "https://before.example/v1.json"}
    assert changeproof.get_snapshot(case_id, "AFTER") == {"label": "After update", "source_url": "https://after.example/v2.json"}
    for snapshot in ("before", "UNKNOWN"):
        with direct_vm.expect_revert("INVALID_SNAPSHOT"):
            changeproof.get_snapshot(case_id, snapshot)


def test_ready_evaluation_and_missing_case_views(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(case_json())
    ready = changeproof.get_evaluation(case_id)
    assert ready["state"] == "READY" and ready["retry_count"] == 0
    assert changeproof.is_finalized(case_id) is False
    missing = "change-" + "0" * 64
    for call in (lambda: changeproof.get_case(missing), lambda: changeproof.get_evaluation(missing), lambda: changeproof.get_snapshot(missing, "BEFORE"), lambda: changeproof.is_finalized(missing)):
        with direct_vm.expect_revert("case not found"):
            call()


def test_anyone_can_create_but_only_creator_can_evaluate(changeproof, direct_vm, direct_alice, direct_bob):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(case_json())
    direct_vm.sender = direct_bob
    with direct_vm.expect_revert("UNAUTHORIZED"):
        changeproof.evaluate(case_id)


def test_malformed_case_id_rejected_before_lookup(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    for value in ("", "change-", "change-" + "0" * 63, "CHANGE-" + "0" * 64):
        with direct_vm.expect_revert("INVALID_CASE_ID"):
            changeproof.get_case(value)
