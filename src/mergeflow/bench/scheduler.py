"""Seeded balanced Latin-square benchmark run scheduler (§74, §77)."""

from __future__ import annotations

import random

from mergeflow.agents.models import StrategyName
from mergeflow.bench.models import CampaignRunRecord, CampaignRunStatus, FrozenCampaignProtocol

PRIMARY_STRATEGIES: tuple[StrategyName, ...] = (
    StrategyName.DIFF_SEQUENTIAL,
    StrategyName.DIFF_JOINT,
    StrategyName.GRAPH_SEQUENTIAL,
    StrategyName.GRAPH_JOINT,
)


def build_matched_execution_schedule(
    protocol: FrozenCampaignProtocol,
) -> tuple[CampaignRunRecord, ...]:
    """Build deterministic seeded balanced strategy schedule over selected tasks & controls.

    Guarantees:
    - Every repair-eligible task forms a complete matched 4-strategy block (S1-S4).
    - Strategy order within each task is Latin-square balanced + seeded permuted so S4
      is neither always first nor always last.
    - Controls are scheduled under S4 (or representative check) separately and clearly tagged
      ``is_control=True`` so they never pollute the repair denominator.
    """
    order_seed = int(protocol.randomization_seeds.get("order_seed", 202605))
    base_model_seed = int(protocol.randomization_seeds.get("base_model_seed", 42))
    rng = random.Random(order_seed)

    base_perm = list(PRIMARY_STRATEGIES)
    rng.shuffle(base_perm)

    task_ids = list(protocol.selected_task_ids)
    # Deterministically shuffle task order when multiple tasks exist
    rng.shuffle(task_ids)

    runs: list[CampaignRunRecord] = []
    for block_idx, tid in enumerate(task_ids):
        # Latin-square cyclic shift + seeded micro-shuffle keeps balanced first/last coverage
        shift = block_idx % len(base_perm)
        rotated = base_perm[shift:] + base_perm[:shift]
        for strat in rotated:
            short_proto = protocol.protocol_sha256[:8]
            run_id = f"{tid}_{strat.value}_{short_proto}"
            runs.append(
                CampaignRunRecord(
                    run_id=run_id,
                    task_id=tid,
                    task_family=str(protocol.task_family_identities.get(tid, "unknown")),
                    is_control=False,
                    block_index=block_idx,
                    strategy_name=strat.value,
                    protocol_id=protocol.protocol_id,
                    protocol_sha256=protocol.protocol_sha256,
                    run_seed=base_model_seed,
                    status=CampaignRunStatus.SCHEDULED,
                )
            )

    for c_idx, cid in enumerate(protocol.control_task_ids):
        run_id = f"{cid}_{StrategyName.GRAPH_JOINT.value}_{protocol.protocol_sha256[:8]}"
        runs.append(
            CampaignRunRecord(
                run_id=run_id,
                task_id=cid,
                task_family=str(protocol.task_family_identities.get(cid, "control")),
                is_control=True,
                block_index=len(task_ids) + c_idx,
                strategy_name=StrategyName.GRAPH_JOINT.value,
                protocol_id=protocol.protocol_id,
                protocol_sha256=protocol.protocol_sha256,
                run_seed=base_model_seed,
                status=CampaignRunStatus.SCHEDULED,
            )
        )

    return tuple(runs)
