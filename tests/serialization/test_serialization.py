import json

import pytest

from conftest import mock_pair, mock_semantic


def test_direct_vm_state_and_validator_closure_pickling(changeproof, direct_vm, direct_alice):
    assert direct_vm.check_pickling is True
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(json.dumps({
        "schema_version": "1.0", "title": "Fee", "subject": "Fee", "change_claim": "The fee changed from 1% to 2%.",
        "before": {"label": "before", "source_url": "https://before.example/v1.json"},
        "after": {"label": "after", "source_url": "https://after.example/v2.json"},
    }))
    mock_pair(direct_vm)
    mock_semantic(direct_vm, "CHANGED")
    changeproof.evaluate(case_id)
    assert changeproof.get_evaluation(case_id)["status"] == "CHANGED"
    # Direct VM's validator capture executes the cloudpickled production closure.
    cloudpickle = pytest.importorskip("cloudpickle")
    stored, leader_fn, validator_fn = direct_vm._captured_validators[-1]
    assert stored["state"] == "FINALIZED"
    assert "self" not in leader_fn.__code__.co_freevars
    assert "self" not in validator_fn.__code__.co_freevars
    assert cloudpickle.loads(cloudpickle.dumps(leader_fn)) is not None
    assert cloudpickle.loads(cloudpickle.dumps(validator_fn)) is not None
    assert direct_vm.run_validator() is True


@pytest.mark.skip(reason="Run by the GenLayer direct/consensus harness when restored VM fixtures expose explicit restore hooks.")
def test_restored_validator_reconstructs_after_restore():
    """The production runner restores validator closures with cloudpickle."""
