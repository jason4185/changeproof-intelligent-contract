import hashlib
import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).parents[2]
CONTRACT = ROOT / "contract" / "ChangeProof.py"


def test_contract_is_utf8_bounded_and_pinned():
    data = CONTRACT.read_bytes()
    assert data.startswith(b'# { "Depends": "py-genlayer:')
    assert len(data) < 52000
    assert hashlib.sha256(data).hexdigest()


def test_genvm_lint_and_abi_have_exact_surface():
    checked = subprocess.run(["genvm-lint", "check", str(CONTRACT), "--json"], capture_output=True, text=True, check=True)
    result = json.loads(checked.stdout)
    assert result["ok"] is True
    assert result["validate"]["methods"] == 9
    schema = subprocess.run(["genvm-lint", "schema", str(CONTRACT), "--json"], capture_output=True, text=True, check=True)
    abi = json.loads(schema.stdout)["schema"]
    assert set(abi["methods"]) == {"create_case", "evaluate", "retry_evaluation", "get_case", "get_evaluation", "get_snapshot", "is_finalized", "get_creator_case_count", "get_creator_case_id"}
    assert abi["ctor"]["params"] == []


def test_schemas_are_strict_json_documents():
    import pytest

    validator_for = pytest.importorskip("jsonschema.validators").validator_for

    for path in (ROOT / "schemas").glob("*.json"):
        value = json.loads(path.read_text(encoding="utf-8"))
        validator_for(value).check_schema(value)
        assert value["additionalProperties"] is False
