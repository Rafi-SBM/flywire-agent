"""Lightweight local Streamlit research workspace.

Run via:
    uv run --extra ui streamlit run src/flywire_agent/ui/app.py
"""

from __future__ import annotations

from pathlib import Path

from flywire_agent.orchestration.graph import deterministic_plan_from_question
from flywire_agent.pipeline import run_pipeline
from flywire_agent.schemas.common import (
    DatasetId,
    DatasetMode,
    ResolutionPolicyMode,
    SnapshotContext,
)
from flywire_agent.schemas.plan import (
    EntityQuerySpec,
    ExecutionPlan,
    QCConfig,
    ResolutionPolicy,
    TraversalSpec,
)
from flywire_agent.visualization.scene import encode_neuroglancer_url


def render_app() -> None:
    import streamlit as st

    st.set_page_config(page_title="flywire-agent Research Workspace", layout="wide")
    st.title("flywire-agent — Uncertainty-Aware Connectome Analysis")
    st.caption(
        "Read-only computational neuroscience workspace. Never hides verification warnings, "
        "ambiguities, or morphological QC flags."
    )

    with st.sidebar:
        st.header("Dataset & Snapshot")
        mode_str = st.selectbox(
            "Dataset Mode",
            [DatasetMode.SYNTHETIC_FIXTURE.value, DatasetMode.STATIC_RELEASE.value],
        )
        version = st.number_input("Materialization Version", value=783, step=1)
        source_ver = st.number_input("Source Version (0 = same)", value=0, step=1)
        policy_str = st.selectbox(
            "Resolution Policy",
            [m.value for m in ResolutionPolicyMode],
        )
        static_dir = st.text_input("Static Data Dir", value="tests/fixtures/v783_biological_excerpt")

    question = st.text_input(
        "Research Question",
        value="Trace 2-hop downstream pathway from LC4 with min_synapses=5",
    )
    root_ids_raw = st.text_input("Explicit Root IDs (comma-separated, optional)", value="")
    direction = st.selectbox(
        "Traversal Mode",
        ["downstream", "upstream", "both", "common_partners", "shortest_paths"],
    )
    hops = st.slider("Hops", min_value=1, max_value=4, value=1)
    min_syn = st.number_input("Min Synapses", min_value=1, value=5)

    if st.button("Run Deterministic Verified Analysis", type="primary"):
        mode = DatasetMode(mode_str)
        base_plan = deterministic_plan_from_question(
            question,
            mode=mode,
            version=int(version),
            source_version=int(source_ver) if source_ver > 0 else None,
        )
        explicit_roots = [int(x.strip()) for x in root_ids_raw.split(",") if x.strip()]
        entities = (
            EntityQuerySpec(
                root_ids=explicit_roots,
                source_materialization=int(source_ver) if source_ver > 0 else None,
            )
            if explicit_roots
            else base_plan.entities
        )
        plan = ExecutionPlan(
            question=question,
            snapshot=SnapshotContext(
                dataset=DatasetId.FAFB_FLYWIRE,
                mode=mode,
                materialization_version=int(version),
                archive_path=static_dir if mode == DatasetMode.STATIC_RELEASE else None,
            ),
            entities=entities,
            resolution_policy=ResolutionPolicy(mode=ResolutionPolicyMode(policy_str)),
            traversal=TraversalSpec(mode=direction, hops=hops, min_synapses=int(min_syn)),  # type: ignore[arg-type]
            qc=QCConfig(enabled=True),
        )
        bundle = run_pipeline(
            plan,
            static_dir=Path(static_dir) if mode == DatasetMode.STATIC_RELEASE else None,
        )

        status = bundle.verification.overall_status.value
        if status in ("AMBIGUOUS", "UNAVAILABLE", "FAILED_VERIFICATION", "FAILED"):
            st.error(f"Verification Status: {status}")
        elif status in ("SUCCESS_WITH_WARNINGS", "PARTIAL"):
            st.warning(f"Verification Status: {status}")
        else:
            st.success(f"Verification Status: {status}")

        tabs = st.tabs(
            [
                "Entity Resolution",
                "Connectivity Graph",
                "Morphological QC",
                "Verification & Provenance",
                "Neuroglancer Scene",
            ]
        )
        with tabs[0]:
            st.dataframe([e.model_dump(mode="json") for e in bundle.resolution.entities])
        with tabs[1]:
            st.dataframe([e.model_dump(mode="json") for e in bundle.graph.edges])
        with tabs[2]:
            st.dataframe([q.model_dump(mode="json") for q in bundle.qc.results])
        with tabs[3]:
            st.json(bundle.verification.model_dump(mode="json"))
            st.json(bundle.manifest.model_dump(mode="json"))
        with tabs[4]:
            st.write("Neuroglancer URL:", encode_neuroglancer_url(bundle.scene))
            st.json(bundle.scene)


if __name__ == "__main__":
    render_app()
