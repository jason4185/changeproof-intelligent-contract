import copy
import json
from types import SimpleNamespace

from conftest import AFTER_URL, BEFORE_URL, load_contract_module, make_case


class Return:
    def __init__(self, calldata):
        self.calldata = calldata


class Web:
    calls = 0

    def get(self, url, headers=None):
        assert headers["Accept-Encoding"] == "identity"
        self.calls += 1
        body = b"Withdrawal fee: 1%" if url == BEFORE_URL else b"Withdrawal fee: 2%"
        return SimpleNamespace(status=200, headers={"Content-Type": b"application/json"}, body=body)


def make_harness(module, tamper=None):
    case = module._validate_case(json.dumps(make_case()))
    case.update({"case_id": "change-" + "a" * 64, "creator": "0x" + "1" * 40, "created_at": 1735689600, "case_digest": module._digest("case", module._case_payload(case))})
    contract = module.ChangeProof.__new__(module.ChangeProof)
    contract._load_case = lambda _case_id: case
    web = Web()
    llm_calls = []

    def exec_prompt(_prompt, response_format=None):
        assert response_format == "json"
        llm_calls.append(True)
        return {"status": "CHANGED"}

    def run_nondet(leader_fn, validator_fn):
        proposal = leader_fn()
        candidate = copy.deepcopy(proposal)
        if tamper is not None:
            tamper(candidate)
        assert validator_fn(Return(candidate)) is (tamper is None)
        return proposal

    fake_gl = SimpleNamespace(
        vm=SimpleNamespace(Return=Return, UserError=RuntimeError, run_nondet_unsafe=run_nondet),
        nondet=SimpleNamespace(web=web, exec_prompt=exec_prompt),
    )
    module.gl = fake_gl
    return contract, case, web, llm_calls


def test_validator_refetches_and_reruns_model():
    module = load_contract_module()
    contract, _, web, llm_calls = make_harness(module)
    proposal = contract._attempt("change-" + "a" * 64, 0, 1735689600)
    assert proposal["status"] == "CHANGED"
    assert web.calls == 4
    assert len(llm_calls) == 2


def test_every_consequential_final_proposal_field_is_bound():
    module = load_contract_module()
    mutations = []
    mutations.append(lambda p: p.update(case_id="change-" + "b" * 64))
    mutations.append(lambda p: p.update(case_digest="b" * 64))
    mutations.append(lambda p: p.update(state="RETRYABLE_FAILURE"))
    mutations.append(lambda p: p.update(retry_count=1))
    mutations.append(lambda p: p.update(observation_digest="b" * 64))
    mutations.append(lambda p: p.update(status="NOT_CHANGED"))
    mutations.append(lambda p: p.update(evaluation_digest="b" * 64))
    mutations.append(lambda p: p.update(result_digest="b" * 64))
    mutations.append(lambda p: p.update(finalized_at=1735689601))

    def mutate_observation(index, field, value):
        def mutation(proposal):
            proposal["source_observations"][index][field] = value
        return mutation

    mutations.extend([
        lambda p: p["source_observations"].pop(),
        lambda p: p["source_observations"].append(copy.deepcopy(p["source_observations"][0])),
        lambda p: p["source_observations"].reverse(),
        mutate_observation(0, "snapshot", "AFTER"),
        mutate_observation(0, "snapshot_index", 1),
        mutate_observation(0, "url", AFTER_URL),
        mutate_observation(0, "status_class", "NOT_FOUND"),
        mutate_observation(0, "available", False),
        mutate_observation(0, "media_accepted", False),
        mutate_observation(0, "redirect_blocked", True),
        mutate_observation(0, "content_digest", "b" * 64),
        lambda p: p.update(extra="malformed"),
    ])
    for mutation in mutations:
        contract, _, _, _ = make_harness(module, mutation)
        contract._attempt("change-" + "a" * 64, 0, 1735689600)


def test_retry_shape_rejects_a_semantic_status_field():
    module = load_contract_module()
    case = module._validate_case(json.dumps(make_case()))
    case.update({"case_id": "change-" + "a" * 64, "creator": "0x" + "1" * 40, "created_at": 1735689600, "case_digest": module._digest("case", module._case_payload(case))})
    contract = module.ChangeProof.__new__(module.ChangeProof)
    contract._load_case = lambda _case_id: case
    class TransientWeb:
        def get(self, _url, headers=None):
            return SimpleNamespace(status=503, headers={}, body=b"down")
    def run_nondet(leader_fn, validator_fn):
        proposal = leader_fn()
        tampered = copy.deepcopy(proposal)
        tampered["status"] = "CHANGED"
        assert validator_fn(Return(tampered)) is False
        return proposal
    module.gl = SimpleNamespace(
        vm=SimpleNamespace(Return=Return, UserError=RuntimeError, run_nondet_unsafe=run_nondet),
        nondet=SimpleNamespace(web=TransientWeb(), exec_prompt=lambda *_args, **_kwargs: {"status": "CHANGED"}),
    )
    proposal = contract._attempt("change-" + "a" * 64, 0, 1735689600)
    assert proposal["state"] == "RETRYABLE_FAILURE" and "status" not in proposal


def test_custom_validator_avoids_nested_sandbox_for_web_and_model_calls():
    """The live runner must not sandbox a validator that performs nondeterministic calls."""
    module = load_contract_module()
    case = module._validate_case(json.dumps(make_case()))
    case.update({
        "case_id": "change-" + "a" * 64,
        "creator": "0x" + "1" * 40,
        "created_at": 1735689600,
        "case_digest": module._digest("case", module._case_payload(case)),
    })
    contract = module.ChangeProof.__new__(module.ChangeProof)
    contract._load_case = lambda _case_id: case
    nested = {"active": False}
    web = Web()

    class GuardedWeb:
        def get(self, url, headers=None):
            if nested["active"]:
                raise RuntimeError("nested nondeterministic web call")
            return web.get(url, headers)

    def exec_prompt(_prompt, response_format=None):
        assert response_format == "json"
        if nested["active"]:
            raise RuntimeError("nested nondeterministic model call")
        return {"status": "CHANGED"}

    def run_nondet(leader_fn, validator_fn):
        proposal = leader_fn()
        nested["active"] = True
        try:
            valid = validator_fn(Return(copy.deepcopy(proposal)))
        finally:
            nested["active"] = False
        assert valid is True, "safe runner sandboxed the nondeterministic validator"
        return proposal

    def run_nondet_unsafe(leader_fn, validator_fn):
        proposal = leader_fn()
        assert validator_fn(Return(copy.deepcopy(proposal))) is True
        return proposal

    module.gl = SimpleNamespace(
        vm=SimpleNamespace(
            Return=Return,
            UserError=RuntimeError,
            run_nondet=run_nondet,
            run_nondet_unsafe=run_nondet_unsafe,
        ),
        nondet=SimpleNamespace(
            web=GuardedWeb(),
            exec_prompt=exec_prompt,
        ),
    )
    proposal = contract._attempt("change-" + "a" * 64, 0, 1735689600)
    assert proposal["status"] == "CHANGED"
    assert web.calls == 4


def test_nondeterministic_closures_do_not_read_contract_storage():
    """The production GenVM nondeterministic context cannot access storage."""
    module = load_contract_module()
    case = module._validate_case(json.dumps(make_case()))
    case.update({
        "case_id": "change-" + "a" * 64,
        "creator": "0x" + "1" * 40,
        "created_at": 1735689600,
        "case_digest": module._digest("case", module._case_payload(case)),
    })
    contract = module.ChangeProof.__new__(module.ChangeProof)
    in_nondet = {"value": False}

    def load_case(_case_id):
        if in_nondet["value"]:
            raise RuntimeError("storage is inaccessible from nondeterministic code")
        return case

    contract._load_case = load_case
    web = Web()
    llm_calls = []

    def exec_prompt(_prompt, response_format=None):
        assert response_format == "json"
        llm_calls.append(True)
        return {"status": "CHANGED"}

    def run_nondet_unsafe(leader_fn, validator_fn):
        in_nondet["value"] = True
        try:
            proposal = leader_fn()
            valid = validator_fn(Return(copy.deepcopy(proposal)))
        finally:
            in_nondet["value"] = False
        assert valid is True
        return proposal

    module.gl = SimpleNamespace(
        vm=SimpleNamespace(
            Return=Return,
            UserError=RuntimeError,
            run_nondet_unsafe=run_nondet_unsafe,
        ),
        nondet=SimpleNamespace(web=web, exec_prompt=exec_prompt),
    )
    proposal = contract._attempt("change-" + "a" * 64, 0, 1735689600)
    assert proposal["status"] == "CHANGED"
    assert web.calls == 4
    assert len(llm_calls) == 2


def test_equivalent_whitespace_variance_keeps_observation_stable():
    module = load_contract_module()
    case = module._validate_case(json.dumps(make_case()))
    case.update({
        "case_id": "change-" + "a" * 64,
        "creator": "0x" + "1" * 40,
        "created_at": 1735689600,
        "case_digest": module._digest("case", module._case_payload(case)),
    })
    contract = module.ChangeProof.__new__(module.ChangeProof)
    contract._load_case = lambda _case_id: case

    class WhitespaceVariantWeb:
        def __init__(self):
            self.calls = 0

        def get(self, url, headers=None):
            assert headers["Accept-Encoding"] == "identity"
            self.calls += 1
            before = self.calls <= 2
            if url == BEFORE_URL:
                body = b"Withdrawal fee: 1%" if before else b"Withdrawal   fee:   1%"
            else:
                body = b"Withdrawal fee: 2%" if before else b"Withdrawal   fee:   2%"
            return SimpleNamespace(status=200, headers={"Content-Type": b"application/json"}, body=body)

    web = WhitespaceVariantWeb()
    llm_calls = []

    def exec_prompt(_prompt, response_format=None):
        assert response_format == "json"
        llm_calls.append(True)
        return {"status": "CHANGED"}

    def run_nondet_unsafe(leader_fn, validator_fn):
        proposal = leader_fn()
        assert validator_fn(Return(copy.deepcopy(proposal))) is True
        return proposal

    module.gl = SimpleNamespace(
        vm=SimpleNamespace(
            Return=Return,
            UserError=RuntimeError,
            run_nondet_unsafe=run_nondet_unsafe,
        ),
        nondet=SimpleNamespace(web=web, exec_prompt=exec_prompt),
    )
    proposal = contract._attempt("change-" + "a" * 64, 0, 1735689600)
    assert proposal["status"] == "CHANGED"
    assert web.calls == 4
    assert len(llm_calls) == 2
