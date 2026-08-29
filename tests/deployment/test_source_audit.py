from pathlib import Path


ROOT = Path(__file__).parents[2]


def test_no_forbidden_dynamic_storage_declarations():
    source = (ROOT / "contract" / "ChangeProof.py").read_text(encoding="utf-8").lower()
    assert ("dyn" + "ray") not in source
    assert ("dyn" + "array") not in source
    assert "treemap[str, str]" in source
    assert "treemap[str, u256]" in source
