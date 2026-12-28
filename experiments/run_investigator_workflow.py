"""End-to-End Investigator Workflow Demonstration on Genuine FlyWire v783 Data.

Executes and inspects:
A. Genuine biological escape workflow (10 left LC4 -> Giant Fiber DNp01 on FlyWire v783)
   generating full manifest, parquet tables, QC report, verification, Neuroglancer scene JSON/URL,
   markdown report, and zero-cache deterministic replay verification.
B. Explicit transparent failure/ambiguity handling (ambiguous split, non-existent ID, unsupported filter).
"""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path
from typing import Any

from flywire_agent.datasets.errors import SchemaValidationError
from flywire_agent.pipeline import replay_bundle, run_pipeline
from flywire_agent.provenance.manifest import verify_artifact_bundle
from flywire_agent.schemas.common import DatasetId, DatasetMode, SnapshotContext
from flywire_agent.schemas.plan import EntityQuerySpec, ExecutionPlan, QCConfig, TraversalSpec
from flywire_agent.visualization.scene import encode_neuroglancer_url


def inspect_neuroglancer_scene(scene: dict[str, Any]) -> dict[str, Any]:
    """Verify segmentation layer source, lossless string IDs, coordinate units, and URL encoding."""
    meta = scene.get("flywire_agent_metadata", {})
    seg_layers = [lyr for lyr in scene.get("layers", []) if lyr.get("type") == "segmentation"]
    all_str_ids = all(
        isinstance(s, str) for lyr in seg_layers for s in lyr.get("segments", [])
    )
    url = encode_neuroglancer_url(scene)
    parsed = urllib.parse.urlparse(url)
    decoded_fragment = json.loads(urllib.parse.unquote(parsed.fragment.lstrip("!")))
    return {
        "coordinate_space": meta.get("coordinate_space"),
        "coordinate_units": meta.get("coordinate_units"),
        "is_synthetic_fixture": meta.get("is_synthetic_fixture"),
        "historical_faithful": meta.get("historical_reconstruction_faithful"),
        "dimensions": scene.get("dimensions"),
        "camera_position_voxels": scene.get("position"),
        "segmentation_sources": [lyr.get("source") for lyr in seg_layers],
        "layer_segment_counts": {lyr.get("name"): len(lyr.get("segments", [])) for lyr in seg_layers},
        "lossless_string_ids_verified": all_str_ids,
        "url_length_chars": len(url),
        "url_roundtrip_valid": len(decoded_fragment.get("layers", [])) == len(scene.get("layers", [])),
    }


def run_phase30(
    data_dir: Path = Path("data/flywire_v783"),
    artifact_dir: Path = Path("artifacts/phase30_lc4_escape_bundle"),
    out_path: Path = Path("experiments/results/investigator_workflow.json"),
) -> dict[str, Any]:
    conn_path = data_dir / "proofread_connections_783.feather"
    if not conn_path.exists():
        raise FileNotFoundError(
            f"Verified real connectivity file missing: {conn_path}. acquire the v783 dataset first."
        )

    bio_ctx = SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
        release_tag="v783-zenodo10676866-annv2.1.0",
        archive_path=str(data_dir),
    )

    # Workflow A: Genuine Biological Escape Pathway (10 left LC4 -> DNp01 Giant Fiber)
    bio_plan = ExecutionPlan(
        question=(
            "Trace direct downstream visual escape targets of 10 left LC4 neurons "
            "and assess Giant Fiber DNp01 connectivity in FlyWire v783"
        ),
        snapshot=bio_ctx,
        entities=EntityQuerySpec(
            root_ids=[
                720575940618002644,
                720575940626916936,
                720575940632769180,
                720575940630484495,
                720575940612518055,
                720575940634517856,
                720575940633580384,
                720575940649229433,
                720575940630998339,
                720575940618723749,
            ]
        ),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
        qc=QCConfig(
            enabled=True,
            stratify_by="super_class",
            max_connected_components=2,
            max_suspicious_terminal_fraction=0.75,
        ),
    )

    bundle = run_pipeline(
        bio_plan,
        static_dir=data_dir,
        out_dir=artifact_dir,
        run_id="phase30_lc4_escape_v783",
    )
    bundle_ok, bundle_issues = verify_artifact_bundle(artifact_dir)
    _, replay_diff = replay_bundle(
        artifact_dir,
        static_dir=data_dir,
        out_dir=artifact_dir.parent / "phase30_lc4_escape_replay",
    )

    partner_totals: dict[int, int] = {}
    partner_types: dict[int, str | None] = {}
    for e in bundle.graph.edges:
        partner_totals[e.post_root_id] = partner_totals.get(e.post_root_id, 0) + e.synapse_count
        partner_types[e.post_root_id] = e.post_cell_type
    top_partners = [
        {
            "root_id": str(pid),
            "cell_type": partner_types.get(pid),
            "total_synapses_from_10_lc4": tot,
        }
        for pid, tot in sorted(partner_totals.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
    ]

    # Workflow B: Transparent handling of unresolved / ambiguous / unsupported cases
    invalid_plan = ExecutionPlan(
        question="Negative control: non-existent root ID in v783",
        snapshot=bio_ctx,
        entities=EntityQuerySpec(root_ids=[720575940999999999]),
        traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
    )
    invalid_bundle = run_pipeline(invalid_plan, static_dir=data_dir)

    ambig_plan = ExecutionPlan(
        question="Negative control: split ID across v630->v783 under fail_closed policy",
        snapshot=SnapshotContext(
            dataset=DatasetId.FAFB_FLYWIRE,
            mode=DatasetMode.SYNTHETIC_FIXTURE,
            materialization_version=783,
        ),
        entities=EntityQuerySpec(root_ids=[720575940990630010], source_materialization=630),
    )
    ambig_bundle = run_pipeline(ambig_plan)

    cleft_rejected = False
    cleft_msg = ""
    try:
        run_pipeline(
            bio_plan.model_copy(
                update={
                    "question": "Negative control: unsupported cleft filter",
                    "traversal": TraversalSpec(mode="downstream", hops=1, min_synapses=5, min_cleft_score=50.0),
                }
            ),
            static_dir=data_dir,
        )
    except SchemaValidationError as exc:
        cleft_rejected = True
        cleft_msg = str(exc)

    report = {
        "experiment": "End-to-End Investigator Workflow",
        "workflow_a_lc4_escape_v783": {
            "run_id": bundle.manifest.run_id,
            "plan_hash_sha256": bundle.manifest.plan_hash_sha256,
            "verification_status": bundle.verification.overall_status.value,
            "warnings": bundle.verification.warnings,
            "errors": bundle.verification.errors,
            "resolved_seed_count": len(bundle.graph.seed_root_ids),
            "edge_count": len(bundle.graph.edges),
            "node_count": len(bundle.graph.node_ids),
            "top_10_downstream_partners": top_partners,
            "qc_summary_counts": bundle.qc.summary_counts,
            "artifact_bundle_dir": str(artifact_dir),
            "artifact_bundle_integrity_ok": bundle_ok,
            "artifact_bundle_issues": bundle_issues,
            "replay_diff": replay_diff,
            "neuroglancer_scene_inspection": inspect_neuroglancer_scene(bundle.scene),
        },
        "workflow_b_failure_and_uncertainty_controls": {
            "invalid_root_id_status": invalid_bundle.verification.overall_status.value,
            "invalid_root_id_disambiguation": invalid_bundle.verification.negative_result_disambiguation,
            "ambiguous_split_status": ambig_bundle.verification.overall_status.value,
            "ambiguous_split_candidates": [
                str(c.candidate_root_id) for c in ambig_bundle.resolution.entities[0].candidate_targets
            ],
            "unsupported_cleft_filter_rejected": cleft_rejected,
            "unsupported_cleft_filter_message": cleft_msg,
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    res = run_phase30()
    print(json.dumps(res, indent=2))
