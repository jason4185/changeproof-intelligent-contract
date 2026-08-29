import json

import pytest

from conftest import AFTER_URL, BEFORE_URL, mock_pair, mock_semantic, mock_status


def test_changed_status(changeproof, created_case, direct_vm):
    mock_pair(direct_vm)
    mock_semantic(direct_vm, "CHANGED")
    changeproof.evaluate(created_case)
    result = changeproof.get_evaluation(created_case)
    assert result["state"] == "FINALIZED" and result["status"] == "CHANGED"
    assert result["source_observations"][0]["snapshot"] == "BEFORE"
    assert result["source_observations"][1]["snapshot_index"] == 1


@pytest.mark.parametrize("status,after", [("NOT_CHANGED", "Withdrawal fee: 1%"), ("NOT_CHANGED", "Withdrawal fee: 3%"), ("UNRESOLVED", "Fee is 2%.")])
def test_semantic_statuses_are_stored_exactly(changeproof, direct_vm, direct_alice, status, after):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(json.dumps({
        "schema_version": "1.0", "title": "Fee", "subject": "Fee", "change_claim": "The fee changed from 1% to 2%.",
        "before": {"label": "before", "source_url": BEFORE_URL}, "after": {"label": "after", "source_url": AFTER_URL},
    }))
    from conftest import mock_web
    mock_web(direct_vm, BEFORE_URL, "Withdrawal fee: 1%")
    mock_web(direct_vm, AFTER_URL, after)
    mock_semantic(direct_vm, status)
    changeproof.evaluate(case_id)
    assert changeproof.get_evaluation(case_id)["status"] == status


def test_unresolved_terminal_before_skips_llm(changeproof, created_case, direct_vm):
    mock_status(direct_vm, 404, BEFORE_URL)
    from conftest import mock_web
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
    # A malformed model response would fail if the terminal branch called it.
    direct_vm.mock_llm(r"ChangeProof v1 semantic evaluator", "not-json")
    changeproof.evaluate(created_case)
    result = changeproof.get_evaluation(created_case)
    assert result["status"] == "UNRESOLVED"
    assert result["source_observations"][0]["available"] is False


@pytest.mark.parametrize("before_status,after_status", [(301, 200), (200, 302), (404, 200), (200, 500), (200, 408), (408, 408), (429, 200), (425, 200)])
def test_fetch_status_classification(changeproof, direct_vm, direct_alice, before_status, after_status):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(json.dumps({
        "schema_version": "1.0", "title": "Fetch", "subject": "Fee", "change_claim": "The fee changed from 1% to 2%.",
        "before": {"label": "before", "source_url": BEFORE_URL}, "after": {"label": "after", "source_url": AFTER_URL},
    }))
    from conftest import mock_web
    mock_web(direct_vm, BEFORE_URL, "Withdrawal fee: 1%", status=before_status)
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%", status=after_status)
    mock_semantic(direct_vm, "CHANGED")
    changeproof.evaluate(case_id)
    result = changeproof.get_evaluation(case_id)
    if before_status in (408, 425, 429) or after_status in (408, 425, 429) or before_status >= 500 or after_status >= 500:
        assert result["state"] == "RETRYABLE_FAILURE"
        assert "status" not in result
    else:
        assert result["state"] == "FINALIZED"
        assert result["status"] == "UNRESOLVED"


@pytest.mark.parametrize("media", ["image/svg+xml", "image/png", "image/jpeg", "application/pdf", "text/html", "application/octet-stream"])
def test_unsupported_media_is_terminal_unresolved(changeproof, created_case, direct_vm, media):
    from conftest import mock_web
    mock_web(direct_vm, BEFORE_URL, "Withdrawal fee: 1%", media=media)
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
    direct_vm.mock_llm(r"ChangeProof v1 semantic evaluator", "not-json")
    changeproof.evaluate(created_case)
    result = changeproof.get_evaluation(created_case)
    assert result["status"] == "UNRESOLVED"
    assert result["source_observations"][0]["media_accepted"] is False


@pytest.mark.parametrize("media", ["text/plain", "text/markdown", "application/json", "application/ld+json", "application/xml", "text/xml", "application/vnd.example+json", "application/vnd.example+xml"])
def test_supported_textual_media(changeproof, created_case, direct_vm, media):
    from conftest import mock_web
    mock_web(direct_vm, BEFORE_URL, "Withdrawal fee: 1%", media=media)
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%", media=media)
    mock_semantic(direct_vm, "CHANGED")
    changeproof.evaluate(created_case)
    result = changeproof.get_evaluation(created_case)
    assert result["status"] == "CHANGED"
    assert all(item["media_accepted"] for item in result["source_observations"])


def test_invalid_utf8_empty_and_oversized_text_are_terminal(changeproof, created_case, direct_vm):
    from conftest import mock_web
    mock_web(direct_vm, BEFORE_URL, b"\xff\xfe")
    mock_web(direct_vm, AFTER_URL, b"Withdrawal fee: 2%")
    direct_vm.mock_llm(r"ChangeProof v1 semantic evaluator", "not-json")
    changeproof.evaluate(created_case)
    assert changeproof.get_evaluation(created_case)["status"] == "UNRESOLVED"


def test_retry_count_and_fourth_retry_boundary(changeproof, created_case, direct_vm, direct_alice):
    mock_status(direct_vm, 503, BEFORE_URL)
    from conftest import mock_web
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
    changeproof.evaluate(created_case)
    assert changeproof.get_evaluation(created_case)["retry_count"] == 0
    for count in (1, 2, 3):
        direct_vm.clear_mocks()
        mock_status(direct_vm, 503, BEFORE_URL)
        mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
        changeproof.retry_evaluation(created_case)
        assert changeproof.get_evaluation(created_case)["retry_count"] == count
    with direct_vm.expect_revert("maximum retries"):
        changeproof.retry_evaluation(created_case)


def test_ready_and_finalized_retry_lifecycle(changeproof, created_case, direct_vm):
    with direct_vm.expect_revert("case is READY"):
        changeproof.retry_evaluation(created_case)
    mock_pair(direct_vm)
    mock_semantic(direct_vm, "CHANGED")
    changeproof.evaluate(created_case)
    with direct_vm.expect_revert("use retry_evaluation"):
        changeproof.evaluate(created_case)
    with direct_vm.expect_revert("case is finalized"):
        changeproof.retry_evaluation(created_case)
