"""18 real biological FlyWire v783 queries (the biological benchmark) using verified v2.1.0 root IDs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from flywire_agent.schemas.common import DatasetId, DatasetMode, ExecutionStatus, SnapshotContext
from flywire_agent.schemas.plan import (
    EntityQuerySpec,
    ExecutionPlan,
    QCConfig,
    TraversalSpec,
)


@dataclass(frozen=True)
class BioBenchmarkTask:
    task_id: str
    domain: str
    publication: str
    plan: ExecutionPlan
    expected_status: ExecutionStatus
    expects_rejection: bool = False
    expects_empty: bool = False
    expected_known_member_ids: tuple[int, ...] = ()
    limitations: str = ""


def _bio_ctx(data_dir: str | Path = "data/flywire_v783") -> SnapshotContext:
    return SnapshotContext(
        dataset=DatasetId.FAFB_FLYWIRE,
        mode=DatasetMode.STATIC_RELEASE,
        materialization_version=783,
        release_tag="v783-zenodo10676866-annv2.1.0",
        archive_path=str(data_dir),
    )


def get_bio_benchmark_tasks(data_dir: str | Path = "data/flywire_v783") -> list[BioBenchmarkTask]:
    """Return 18 verified real-data FlyWire v783 queries (16 biological + 2 invalid-query controls)."""
    ctx = _bio_ctx(data_dir)
    qc_off_unless_local = QCConfig(enabled=True, stratify_by="super_class")

    return [
        BioBenchmarkTask(
            task_id="BIO01_LC4_left_to_DNp01_escape",
            domain="visual_escape",
            publication="Dorkenwald et al. (Nature 2024); Schlegel et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Trace downstream targets of 10 left LC4 neurons onto Giant Fiber DNp01",
                snapshot=ctx,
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
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_known_member_ids=(720575940622838154,),
            limitations="Chemical synapses only; omits gap junctions.",
        ),
        BioBenchmarkTask(
            task_id="BIO02_LPLC2_left_to_DNp01_looming",
            domain="visual_escape",
            publication="Dorkenwald et al. (Nature 2024); Shiu et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Trace downstream targets of 10 left LPLC2 neurons onto Giant Fiber DNp01",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[
                        720575940631380695,
                        720575940639109795,
                        720575940635307639,
                        720575940626414279,
                        720575940623262461,
                        720575940641552347,
                        720575940613145258,
                        720575940641704656,
                        720575940638626118,
                        720575940632129848,
                    ]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_known_member_ids=(720575940622838154,),
            limitations="Subset of 10 left LPLC2 neurons; chemical synapses only.",
        ),
        BioBenchmarkTask(
            task_id="BIO03_LC4_LPLC2_common_partners",
            domain="visual_escape_convergence",
            publication="Dorkenwald et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Find common downstream partners of left LC4 and LPLC2 sample neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[
                        720575940618002644,
                        720575940626916936,
                        720575940631380695,
                        720575940639109795,
                    ]
                ),
                traversal=TraversalSpec(mode="common_partners", hops=1, min_synapses=5, top_k=50),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            expected_known_member_ids=(720575940622838154,),
            limitations="Intersection across 4 sampled neurons.",
        ),
        BioBenchmarkTask(
            task_id="BIO04_DNp01_bilateral_upstream",
            domain="giant_fiber_motor",
            publication="Dorkenwald et al. (Nature 2024); Schlegel et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Identify top upstream inputs onto bilateral Giant Fiber DNp01 neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(root_ids=[720575940632499757, 720575940622838154]),
                traversal=TraversalSpec(mode="upstream", hops=1, min_synapses=10, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Synapse count ranking does not imply equal physiological EPSP efficacy.",
        ),
        BioBenchmarkTask(
            task_id="BIO05_EPG_compass_downstream",
            domain="navigation_compass",
            publication="Schlegel et al. (Nature 2024); Dorkenwald et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Trace direct downstream partners of 3 right EPG compass neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[720575940614297640, 720575940626449082, 720575940619006272]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Static anatomical connectivity without dynamic heading activity.",
        ),
        BioBenchmarkTask(
            task_id="BIO06_EPG_2hop_central_complex",
            domain="navigation_multihop",
            publication="Schlegel et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="2-hop downstream traversal from right EPG neuron 720575940614297640",
                snapshot=ctx,
                entities=EntityQuerySpec(root_ids=[720575940614297640]),
                traversal=TraversalSpec(mode="downstream", hops=2, min_synapses=10, top_k=15),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Bounded to top_k=15 per hop; cyclic central complex pairs deduplicated by earliest hop.",
        ),
        BioBenchmarkTask(
            task_id="BIO07_PFL3_to_DNa02_steering",
            domain="navigation_steering",
            publication="Schlegel et al. (Nature 2024); Dorkenwald et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Trace downstream steering targets of 4 PFL3 neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[
                        720575940638901875,
                        720575940628587202,
                        720575940636868186,
                        720575940620202266,
                    ]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="4 of 24 PFL3 neurons sampled.",
        ),
        BioBenchmarkTask(
            task_id="BIO08_hDeltaB_navigation_downstream",
            domain="navigation_fanshaped",
            publication="Schlegel et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Trace downstream partners of 3 hDeltaB fan-shaped body neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[720575940619141254, 720575940604110513, 720575940636923108]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="3 of 18 hDeltaB neurons sampled.",
        ),
        BioBenchmarkTask(
            task_id="BIO09_ORN_DA1_to_DA1_lPN",
            domain="olfactory_sensory",
            publication="Dorkenwald et al. (Nature 2024); Bates et al. (eLife 2020)",
            plan=ExecutionPlan(
                question="Trace downstream targets of right ORN_DA1 sensory neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[
                        720575940617626781,
                        720575940623317261,
                        720575940620538806,
                        720575940624211640,
                        720575940629963116,
                    ]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=10, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Antennal ORN axons truncated at antennal nerve entry.",
        ),
        BioBenchmarkTask(
            task_id="BIO10_DA1_lPN_2hop_MB_LH",
            domain="olfactory_multihop",
            publication="Schlegel et al. (Nature 2024); Dorkenwald et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="2-hop downstream traversal from right DA1_lPN neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(root_ids=[720575940604407468, 720575940623543881]),
                traversal=TraversalSpec(mode="downstream", hops=2, min_synapses=10, top_k=15),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Top-k=15 truncation per hop.",
        ),
        BioBenchmarkTask(
            task_id="BIO11_DM1_lPN_downstream",
            domain="olfactory_projection",
            publication="Dorkenwald et al. (Nature 2024); Bates et al. (eLife 2020)",
            plan=ExecutionPlan(
                question="Trace downstream partners of right DM1_lPN 720575940619071005",
                snapshot=ctx,
                entities=EntityQuerySpec(root_ids=[720575940619071005]),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Single hemisphere uniglomerular PN.",
        ),
        BioBenchmarkTask(
            task_id="BIO12_MBON01_upstream_learning",
            domain="mushroom_body_memory",
            publication="Schlegel et al. (Nature 2024); Eckstein et al. (Cell 2024)",
            plan=ExecutionPlan(
                question="Identify top upstream Kenyon cell and modulatory inputs to bilateral MBON01",
                snapshot=ctx,
                entities=EntityQuerySpec(root_ids=[720575940624117245, 720575940643309197]),
                traversal=TraversalSpec(mode="upstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Top-k=25 captures strongest Kenyon cell inputs; excludes sub-threshold weights < 5.",
        ),
        BioBenchmarkTask(
            task_id="BIO13_gustatory_SEZ_downstream",
            domain="feeding_gustatory",
            publication="Shiu et al. (Nature 2024); Dorkenwald et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Trace downstream SEZ targets of 5 left gustatory receptor neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[
                        720575940628673474,
                        720575940621375231,
                        720575940625507870,
                        720575940635791167,
                        720575940629270339,
                    ]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Peripheral taste modality not subdivided in v2.1.0; nerve-entry truncation.",
        ),
        BioBenchmarkTask(
            task_id="BIO14_motor_SEZ_upstream",
            domain="feeding_motor",
            publication="Shiu et al. (Nature 2024); Schlegel et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Identify upstream premotor inputs onto 3 left central-brain motor neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[720575940628372613, 720575940625799513, 720575940648804217]
                ),
                traversal=TraversalSpec(mode="upstream", hops=1, min_synapses=10, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="Motor axons exit brain at nerves; excludes VNC neuromuscular targets.",
        ),
        BioBenchmarkTask(
            task_id="BIO15_JO_B_grooming_downstream",
            domain="grooming_mechanosensory",
            publication="Dorkenwald et al. (Nature 2024); Shiu et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Trace downstream antennal mechanosensory targets of 5 left JO-B neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[
                        720575940606871497,
                        720575940623745869,
                        720575940644057635,
                        720575940630630225,
                        720575940624594276,
                    ]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="5 of 299 JO-B neurons sampled; chemical synapses only.",
        ),
        BioBenchmarkTask(
            task_id="BIO16_T4a_motion_downstream",
            domain="optic_motion",
            publication="Matsliah et al. (Nature 2024); Lappalainen et al. (Nature 2024)",
            plan=ExecutionPlan(
                question="Trace downstream motion-processing partners of 3 T4a neurons",
                snapshot=ctx,
                entities=EntityQuerySpec(
                    root_ids=[720575940605852192, 720575940617407705, 720575940629088508]
                ),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5, top_k=25),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.SUCCESS,
            limitations="3 retinotopic T4a columns sampled; does not predict direction-selective gain.",
        ),
        BioBenchmarkTask(
            task_id="BIO17_invalid_nonexistent_id_rejection",
            domain="negative_control_invalid_id",
            publication="flywire-agent QA validation",
            plan=ExecutionPlan(
                question="Query guaranteed non-existent root ID 720575940999999999 in v783",
                snapshot=ctx,
                entities=EntityQuerySpec(root_ids=[720575940999999999]),
                traversal=TraversalSpec(mode="downstream", hops=1, min_synapses=5),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.FAILED,
            expects_rejection=True,
            expects_empty=True,
            limitations="Negative control testing invalid-ID vs biological-absence disambiguation.",
        ),
        BioBenchmarkTask(
            task_id="BIO18_unsupported_cleft_filter_rejection",
            domain="negative_control_unsupported_filter",
            publication="flywire-agent QA validation",
            plan=ExecutionPlan(
                question="Request unsupported min_cleft_score on proofread_connections_783.feather",
                snapshot=ctx,
                entities=EntityQuerySpec(root_ids=[720575940618002644]),
                traversal=TraversalSpec(
                    mode="downstream", hops=1, min_synapses=5, min_cleft_score=50.0
                ),
                qc=qc_off_unless_local,
            ),
            expected_status=ExecutionStatus.FAILED,
            expects_rejection=True,
            limitations="Negative control verifying adapter refuses silent filter dropping.",
        ),
    ]
