import copy
import json

import pytest

from conftest import AFTER_URL, BEFORE_URL, mock_pair, mock_semantic, mock_status, mock_web


def prepare_finalized(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(json.dumps({
        "schema_version": "1.0",
        "title": "Fee",
        "subject": "Fee",
        "change_claim": "The fee changed from 1% to 2%.",
        "before": {"label": "before", "source_url": BEFORE_URL},
        "after": {"label": "after", "source_url": AFTER_URL},
    }))
    mock_pair(direct_vm)
    mock_semantic(direct_vm, "CHANGED")
    changeproof.evaluate(case_id)
    return case_id, copy.deepcopy(direct_vm._captured_validators[-1][0])


def install_finalized_mocks(direct_vm, before="Withdrawal fee: 1%", after="Withdrawal fee: 2%", status="CHANGED"):
    direct_vm.clear_mocks()
    mock_web(direct_vm, BEFORE_URL, before)
    mock_web(direct_vm, AFTER_URL, after)
    mock_semantic(direct_vm, status)


def prepare_retryable(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(json.dumps({
        "schema_version": "1.0",
        "title": "Fee",
        "subject": "Fee",
        "change_claim": "The fee changed from 1% to 2%.",
        "before": {"label": "before", "source_url": BEFORE_URL},
        "after": {"label": "after", "source_url": AFTER_URL},
    }))
    mock_status(direct_vm, 503, BEFORE_URL)
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
    changeproof.evaluate(case_id)
    for _ in (1, 2):
        direct_vm.clear_mocks()
        mock_status(direct_vm, 503, BEFORE_URL)
        mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
        changeproof.retry_evaluation(case_id)
    return case_id


def test_validator_refetches_both_snapshots_and_reruns_semantic_evaluation(
    changeproof, direct_vm, direct_alice
):
    _, leader = prepare_finalized(changeproof, direct_vm, direct_alice)

    # The leader's content is no longer available to the validator. Different
    # validator content changes the independently rebuilt observation digest.
    install_finalized_mocks(direct_vm, before="Withdrawal fee: 1%", after="Withdrawal fee: 3%", status="CHANGED")
    assert direct_vm.run_validator(leader_result=leader) is False

    # With the original evidence, a different model status is rejected. This
    # isolates the semantic rerun from the source-observation comparison.
    install_finalized_mocks(direct_vm, status="NOT_CHANGED")
    assert direct_vm.run_validator(leader_result=leader) is False

    # A fresh independent reconstruction with the original content and model
    # result is accepted.
    install_finalized_mocks(direct_vm)
    assert direct_vm.run_validator(leader_result=leader) is True


def test_react_package_version_transition_reaches_agreement(
    changeproof, direct_vm, direct_alice
):
    before_url = "https://cdn.jsdelivr.net/npm/react@19.1.0/package.json"
    after_url = "https://cdn.jsdelivr.net/npm/react@19.1.1/package.json"
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(json.dumps({
        "schema_version": "1.0",
        "title": "React package version",
        "subject": "React package version",
        "change_claim": "The React package version changed from 19.1.0 to 19.1.1.",
        "before": {"label": "React 19.1.0", "source_url": before_url},
        "after": {"label": "React 19.1.1", "source_url": after_url},
    }))
    mock_web(direct_vm, before_url, '{"name":"react","version":"19.1.0"}')
    mock_web(direct_vm, after_url, '{"name":"react","version":"19.1.1"}')
    mock_semantic(direct_vm, "CHANGED")

    changeproof.evaluate(case_id)
    leader = copy.deepcopy(direct_vm._captured_validators[-1][0])

    # The validator receives the same independent evidence and independently
    # reruns the semantic call; it does not reuse the leader's local body.
    direct_vm.clear_mocks()
    mock_web(direct_vm, before_url, '{"name":"react","version":"19.1.0"}')
    mock_web(direct_vm, after_url, '{"name":"react","version":"19.1.1"}')
    mock_semantic(direct_vm, "CHANGED")
    assert direct_vm.run_validator(leader_result=leader) is True
    assert changeproof.get_evaluation(case_id)["status"] == "CHANGED"


@pytest.mark.parametrize(
    "mutator",
    [
        lambda p: p.update(case_id="change-" + "b" * 64),
        lambda p: p.update(case_digest="b" * 64),
        lambda p: p.update(state="RETRYABLE_FAILURE"),
        lambda p: p.update(retry_count=1),
        lambda p: p.update(observation_digest="b" * 64),
        lambda p: p.update(status="NOT_CHANGED"),
        lambda p: p.update(evaluation_digest="b" * 64),
        lambda p: p.update(result_digest="b" * 64),
        lambda p: p.update(finalized_at=1735689601),
        lambda p: p.pop("source_observations"),
        lambda p: p["source_observations"].append(copy.deepcopy(p["source_observations"][0])),
        lambda p: p["source_observations"].reverse(),
        lambda p: p["source_observations"][0].update(snapshot="AFTER"),
        lambda p: p["source_observations"][0].update(snapshot_index=1),
        lambda p: p["source_observations"][0].update(url=AFTER_URL),
        lambda p: p["source_observations"][0].update(status_class="NOT_FOUND"),
        lambda p: p["source_observations"][0].update(available=False),
        lambda p: p["source_observations"][0].update(media_accepted=False),
        lambda p: p["source_observations"][0].update(redirect_blocked=True),
        lambda p: p["source_observations"][0].update(content_digest="b" * 64),
        lambda p: p.update(extra="malformed"),
        lambda p: p.clear(),
    ],
)
def test_validator_rejects_complete_proposal_tampering(changeproof, direct_vm, direct_alice, mutator):
    _, leader = prepare_finalized(changeproof, direct_vm, direct_alice)
    tampered = copy.deepcopy(leader)
    mutator(tampered)
    install_finalized_mocks(direct_vm)
    assert direct_vm.run_validator(leader_result=tampered) is False


def test_retry_proposal_has_no_semantic_status_and_rejects_injected_status(
    changeproof, direct_vm, direct_alice
):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(json.dumps({
        "schema_version": "1.0",
        "title": "Fee",
        "subject": "Fee",
        "change_claim": "The fee changed from 1% to 2%.",
        "before": {"label": "before", "source_url": BEFORE_URL},
        "after": {"label": "after", "source_url": AFTER_URL},
    }))
    mock_status(direct_vm, 503, BEFORE_URL)
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
    changeproof.evaluate(case_id)
    leader = copy.deepcopy(direct_vm._captured_validators[-1][0])
    assert leader["state"] == "RETRYABLE_FAILURE"
    assert "status" not in leader

    tampered = copy.deepcopy(leader)
    tampered["status"] = "CHANGED"
    direct_vm.clear_mocks()
    mock_status(direct_vm, 503, BEFORE_URL)
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
    assert direct_vm.run_validator(leader_result=tampered) is False


def test_final_retry_transient_terminalizes_and_validator_reconstructs_it(
    changeproof, direct_vm, direct_alice
):
    case_id = prepare_retryable(changeproof, direct_vm, direct_alice)
    direct_vm.clear_mocks()
    mock_status(direct_vm, 503, BEFORE_URL)
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
    changeproof.retry_evaluation(case_id)
    leader = copy.deepcopy(direct_vm._captured_validators[-1][0])
    assert leader["state"] == "FINALIZED"
    assert leader["status"] == "UNRESOLVED" and leader["retry_count"] == 3
    assert leader["source_observations"][0]["status_class"] == "TRANSIENT"

    direct_vm.clear_mocks()
    mock_status(direct_vm, 503, BEFORE_URL)
    mock_web(direct_vm, AFTER_URL, "Withdrawal fee: 2%")
    assert direct_vm.run_validator(leader_result=leader) is True

    tampered_state = copy.deepcopy(leader)
    tampered_state["state"] = "RETRYABLE_FAILURE"
    assert direct_vm.run_validator(leader_result=tampered_state) is False

    tampered_status = copy.deepcopy(leader)
    tampered_status["status"] = "CHANGED"
    assert direct_vm.run_validator(leader_result=tampered_status) is False
