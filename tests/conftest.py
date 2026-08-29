import copy
import importlib.util
import json
import re
import sys
import types
from pathlib import Path

import pytest


BASE_TIME = "2025-01-01T00:00:00Z"
BEFORE_URL = "https://before.example/v1.json"
AFTER_URL = "https://after.example/v2.json"
BEFORE_BODY = "Withdrawal fee: 1%"
AFTER_BODY = "Withdrawal fee: 2%"


def address_text(value):
    if isinstance(value, bytes):
        return "0x" + value.hex()
    candidate = getattr(value, "as_hex", None)
    if callable(candidate):
        return candidate().lower()
    if isinstance(candidate, str):
        return candidate.lower()
    return str(value).lower()


def warp_transaction(vm, timestamp=BASE_TIME):
    vm.warp(timestamp)
    sdk_gl = sys.modules.get("genlayer.gl")
    if sdk_gl is not None and getattr(sdk_gl, "message_raw", None) is not None:
        sdk_gl.message_raw["datetime"] = timestamp


def make_case(**overrides):
    value = {
        "schema_version": "1.0",
        "title": "Protocol Withdrawal Fee Change",
        "subject": "Protocol X withdrawal fee",
        "change_claim": "The withdrawal fee changed from 1% to 2%.",
        "before": {"label": "Before update", "source_url": BEFORE_URL},
        "after": {"label": "After update", "source_url": AFTER_URL},
    }
    value.update(overrides)
    return value


def case_json(**overrides):
    return json.dumps(make_case(**overrides), ensure_ascii=False, separators=(",", ":"))


def mock_web(vm, url, body=BEFORE_BODY, status=200, media="application/json"):
    if isinstance(body, str):
        body = body.encode("utf-8")
    vm.mock_web(
        re.escape(url) + r"$",
        {
            "response": {
                "status": status,
                "headers": {"Content-Type": media.encode("ascii")},
                "body": body,
            },
            "method": "GET",
        },
    )


def mock_pair(vm, before=BEFORE_BODY, after=AFTER_BODY):
    mock_web(vm, BEFORE_URL, before)
    mock_web(vm, AFTER_URL, after)


def mock_status(vm, status, url=BEFORE_URL):
    mock_web(vm, url, b"unavailable", status=status)


def mock_semantic(vm, status):
    vm.mock_llm(r"ChangeProof v1 semantic evaluator", json.dumps({"status": status}))


def load_contract_module():
    path = Path(__file__).parents[1] / "contract" / "ChangeProof.py"
    spec = importlib.util.spec_from_file_location("changeproof_test_module", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    try:
        spec.loader.exec_module(module)
    except ModuleNotFoundError as error:
        if error.name != "genlayer":
            raise
        fake_gl = types.SimpleNamespace()
        fake_gl.vm = types.SimpleNamespace(UserError=RuntimeError)
        fake_gl.Contract = object

        class Public:
            @staticmethod
            def view(fn):
                return fn

            class Write:
                def __call__(self, fn):
                    return fn

            write = Write()

        fake_gl.public = Public()

        class StorageType:
            @classmethod
            def __class_getitem__(cls, value):
                return cls

        fake = types.ModuleType("genlayer")
        fake.__all__ = ["gl", "TreeMap", "u256", "Address"]
        fake.gl = fake_gl
        fake.TreeMap = StorageType
        fake.u256 = int
        fake.Address = str
        previous = sys.modules.get("genlayer")
        sys.modules["genlayer"] = fake
        try:
            spec.loader.exec_module(module)
        finally:
            if previous is None:
                sys.modules.pop("genlayer", None)
            else:
                sys.modules["genlayer"] = previous
    return module


@pytest.fixture
def changeproof(direct_vm, direct_deploy, direct_alice):
    direct_vm.check_pickling = True
    warp_transaction(direct_vm)
    direct_vm.sender = direct_alice
    return direct_deploy("contract/ChangeProof.py")


@pytest.fixture
def created_case(changeproof, direct_vm, direct_alice):
    direct_vm.sender = direct_alice
    case_id = changeproof.create_case(case_json())
    return case_id


def clone(value):
    return copy.deepcopy(value)


def pytest_collection_modifyitems(config, items):
    """Keep the repository test command useful without the optional GenLayer VM plugin."""
    has_direct_plugin = any(
        "gltest.direct.pytest_plugin" in getattr(plugin, "__name__", "")
        or "gltest.direct.pytest_plugin" in getattr(plugin, "__module__", "")
        for plugin in config.pluginmanager.get_plugins()
    )
    if has_direct_plugin:
        return
    skip = pytest.mark.skip(reason="GenLayer direct/consensus VM fixtures are not installed in this environment")
    for item in items:
        if any(name in item.fixturenames for name in ("direct_vm", "direct_deploy", "changeproof", "created_case")):
            item.add_marker(skip)
