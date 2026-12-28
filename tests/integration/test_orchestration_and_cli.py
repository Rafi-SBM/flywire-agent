"""Integration tests for bounded LangGraph orchestration and Typer CLI."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from flywire_agent.cli.app import app
from flywire_agent.orchestration.graph import parse_llm_plan_json, run_controlled_workflow
from flywire_agent.schemas.common import DatasetId, DatasetMode, ExecutionStatus, SnapshotContext

runner = CliRunner()


def test_orchestration_deterministic_and_snapshot_lock_guard() -> None:
    state = run_controlled_workflow(
        "Trace 2-hop downstream pathway from LC4 with min_synapses=5",
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        version=783,
    )
    assert state["verification"] is not None
    assert state["verification"].overall_status in (
        ExecutionStatus.SUCCESS,
        ExecutionStatus.SUCCESS_WITH_WARNINGS,
    )

    # Ambiguous split transitions cleanly to clarification_required without fabricating IDs
    ambig_state = run_controlled_workflow(
        "Resolve root 720575940990630010",
        mode=DatasetMode.SYNTHETIC_FIXTURE,
        version=783,
        source_version=630,
    )
    assert ambig_state["clarification_required"] is True
    assert ambig_state["verification"] is not None
    assert ambig_state["verification"].overall_status == ExecutionStatus.AMBIGUOUS

    # Reject LLM plan attempting silent snapshot change
    bad_json = '{"question":"x","snapshot":{"dataset":"fafb_flywire","mode":"synthetic_fixture","materialization_version":810},"entities":{"root_ids":["720575940990000001"]}}'
    with pytest.raises(ValueError, match="pinned dataset/mode/materialization_version"):
        parse_llm_plan_json(
            bad_json,
            expected_snapshot=SnapshotContext(
                dataset=DatasetId.FAFB_FLYWIRE,
                mode=DatasetMode.SYNTHETIC_FIXTURE,
                materialization_version=783,
            ),
        )


def test_cli_end_to_end_commands(tmp_path: Path) -> None:
    res_doc = runner.invoke(app, ["doctor"])
    assert res_doc.exit_code == 0

    res_ds = runner.invoke(app, ["datasets", "list"])
    assert res_ds.exit_code == 0
    assert "fafb_flywire" in res_ds.stdout

    out_dir = tmp_path / "cli_run"
    res_run = runner.invoke(
        app,
        [
            "run",
            "--question",
            "CLI test KCab-p",
            "--root-id",
            "720575940990000005",
            "--out-dir",
            str(out_dir),
        ],
    )
    assert res_run.exit_code == 0

    res_ver = runner.invoke(app, ["verify", str(out_dir)])
    assert res_ver.exit_code == 0

    res_ren = runner.invoke(app, ["render", str(out_dir), "--url"])
    assert res_ren.exit_code == 0
    assert "https://neuroglancer-demo.appspot.com/#!" in res_ren.stdout
