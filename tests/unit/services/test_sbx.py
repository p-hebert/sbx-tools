"""Require the expected identity, mount set and MCP isolation on reuse."""

import json
import subprocess
from unittest.mock import call, patch

import pytest

from sbx_tools.core.validation import ToolError
from sbx_tools.services import sbx


def test_start_checks_existence_before_run_when_named():
    with patch.object(sbx, "run", autospec=True) as run:
        sbx.start("demo")
    assert run.call_args_list == [
        call("sbx", "inspect", "demo", stdout=subprocess.DEVNULL),
        call("sbx", "run", "-d", "--name", "demo"),
    ]


@pytest.fixture
def inspection(tmp_path):
    source = str(tmp_path.resolve())
    return {
        "id": "vm-1",
        "name": "demo",
        "agent": "codex",
        "workspace": source,
        "source_repo_dir": source,
        "host_mounts": [
            {
                "host_path": source,
                "container_target": "/run/sandbox/source",
                "read_only": True,
            }
        ],
        "runtime_mounts": [],
        "mcp_mode": "static",
        "mcp_servers": [],
    }


@pytest.mark.parametrize("references", [True, False])
def test_inspect_returns_identity_when_exact_read_only_mounts_match(
    tmp_path, inspection, references
):
    refs = tmp_path / "refs" if references else None
    if references:
        inspection["host_mounts"].insert(
            0,
            {
                "host_path": str(refs.resolve()),
                "container_target": "/references",
                "read_only": True,
            },
        )
    with patch.object(sbx, "run", autospec=True) as run:
        run.return_value.stdout = json.dumps(inspection)
        assert sbx.inspect_project("demo", tmp_path, refs, "vm-1") == "vm-1"
    run.assert_called_once_with(
        "sbx", "inspect", "demo", "--format", "json", capture_output=True, text=True
    )


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"id": ""}, "Sandbox ID missing"),
        ({"id": "vm-2"}, "Sandbox ID changed"),
        ({"agent": "other"}, "name or agent mismatch"),
        ({"name": "other"}, "name or agent mismatch"),
        ({"workspace": "other"}, "workspace/source mismatch"),
        ({"source_repo_dir": "other"}, "workspace/source mismatch"),
        ({"host_mounts": None}, "host mounts missing"),
        ({"host_mounts": []}, "host mounts differ"),
        ({"host_mounts": [{"read_only": True}]}, "Malformed host mount"),
        ({"runtime_mounts": ["unexpected"]}, "Unexpected runtime mounts"),
        ({"mcp_mode": "auto"}, "Unexpected MCP sharing"),
        ({"mcp_servers": ["extra"]}, "Unexpected MCP sharing"),
    ],
    ids=[
        "missing-id",
        "changed-id",
        "agent",
        "name",
        "workspace",
        "source",
        "missing-mounts",
        "empty-mounts",
        "invalid-mount",
        "runtime-mount",
        "dynamic-mcp",
        "extra-mcp",
    ],
)
def test_inspect_refuses_reuse_when_vm_does_not_match(
    tmp_path, inspection, overrides, reason
):
    with patch.object(sbx, "invoke", autospec=True) as invoke:
        invoke.return_value.stdout = json.dumps(inspection | overrides)
        with pytest.raises(ToolError, match=reason):
            sbx.inspect_project("demo", tmp_path, expected_id="vm-1")
    invoke.assert_called_once()


@pytest.mark.parametrize(
    "change", ["duplicate", "writable", "redirected", "missing-refs"]
)
def test_inspect_refuses_reuse_when_mount_permissions_or_paths_differ(
    tmp_path, inspection, change
):
    mounts = inspection["host_mounts"]
    refs = None
    if change == "duplicate":
        mounts.append(mounts[0])
    elif change == "writable":
        mounts[0]["read_only"] = False
    elif change == "redirected":
        mounts[0]["container_target"] = "/other"
    else:
        refs = tmp_path / "refs"
    reason = "writable host mount" if change == "writable" else "host mounts differ"
    with patch.object(sbx, "invoke", autospec=True) as invoke:
        invoke.return_value.stdout = json.dumps(inspection)
        with pytest.raises(ToolError, match=reason):
            sbx.inspect_project("demo", tmp_path, refs)
