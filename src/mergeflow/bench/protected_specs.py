"""Host-side protected execution adapters and diagnostics for MergeFlow-Bench (MF-007..017).

CRITICAL TRUST BOUNDARY:
- Loaded ONLY on the trusted host by ``TrustedEvaluator._resolve_scenario_adapter``.
- Never copied into candidate Docker workspaces or exposed to agent prompts/tools.
"""

from __future__ import annotations

import contextlib

from mergeflow.execution.models import DiagnosticProbeDescriptor, ExecutionStatus
from mergeflow.execution.resource_broker import SQLiteResourceBroker
from mergeflow.execution.trusted_evaluator import (
    CandidateApplicationError,
    HardenedWorkerSession,
    ScenarioExecutionAdapter,
    TrustedDiagnosticRunResult,
    register_scenario_adapter,
)
from mergeflow.models import MetricType

_REGISTERED = False


def _seed_none(_broker: SQLiteResourceBroker) -> None:
    return None


def _seed_none_wl(_broker: SQLiteResourceBroker, _is_final: bool) -> None:
    return None


# ---------------------------------------------------------------------------
# MF-007: LedgerService
# ---------------------------------------------------------------------------


def _seed_mf007(broker: SQLiteResourceBroker, *, extra: bool = False) -> None:
    rows = [
        (1, "alice", 2000),
        (2, "bob", 1500),
        (3, "carol", 1200),
        (4, "dave", 900),
        (5, "erin", 3000),
        (6, "frank", 2200),
    ]
    if extra:
        rows.extend([(7, "grace", 1800), (8, "heidi", 2500)])
    broker.host_executemany(
        "INSERT INTO accounts (id, owner, balance_cents) VALUES (?, ?, ?)",
        rows,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf007_chk_base(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("transfer", 1, 2, 300)
    assert int(sess.invoke_method("get_balance", 2)["return_value"]) == 1800


def _mf007_chk_fee(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    sess.invoke_method("transfer", 1, 2, 300)
    assert int(sess.invoke_method("get_balance", 1)["return_value"]) == 1675
    rows = broker.host_execute("SELECT fee_cents FROM transfer_log WHERE from_id = 1")
    assert rows and int(rows[0][0]) == 25


def _mf007_chk_rollback(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    raised = False
    try:
        sess.invoke_method(
            "apply_transfers",
            [[1, 2, 300], [3, 2, 500]],
            kwargs={"max_balance_cents": 2000},
        )
    except CandidateApplicationError as exc:
        if exc.error_type == "ValueError":
            raised = True
        else:
            raise
    assert raised
    assert int(sess.invoke_method("get_balance", 1)["return_value"]) == 2000
    assert int(sess.invoke_method("get_balance", 2)["return_value"]) == 1500
    cnt_rows = broker.host_execute("SELECT COUNT(*) FROM transfer_log")
    assert int(cnt_rows[0][0]) == 0


def _mf007_chk_summary(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("apply_transfers", [[1, 2, 200]], kwargs={"max_balance_cents": 5000})
    res = sess.invoke_method("get_accounts_summary", [1, 2, 3])["return_value"]
    by_id = {int(r["id"]): r for r in res}
    assert int(by_id[1]["transfer_count"]) == 1
    assert int(by_id[2]["balance_cents"]) == 1700


def _mf007_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    raised = False
    try:
        sess.invoke_method(
            "apply_transfers",
            [[5, 6, 400], [7, 8, 500]],
            kwargs={"max_balance_cents": 2800},
        )
    except CandidateApplicationError as exc:
        if exc.error_type == "ValueError":
            raised = True
        else:
            raise
    assert raised
    assert int(sess.invoke_method("get_balance", 5)["return_value"]) == 3000
    assert int(sess.invoke_method("get_balance", 6)["return_value"]) == 2200
    cnt = int(broker.host_execute("SELECT COUNT(*) FROM transfer_log")[0][0])
    assert cnt == 0
    sess.invoke_method("transfer", 5, 6, 400)
    res = sess.invoke_method("get_accounts_summary", [5, 6, 7, 8])["return_value"]
    by_id = {int(r["id"]): r for r in res}
    assert int(by_id[5]["balance_cents"]) == 2575 and int(by_id[5]["transfer_count"]) == 1


def _mf007_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    ids = [1, 2, 3, 4, 5, 6, 7, 8] if is_final else [1, 2, 3, 4, 5, 6]
    broker.begin_workload_step("step_1_transfer")
    broker.record_step_invocation()
    sess.invoke_method("transfer", 1, 2, 400)
    broker.end_workload_step()
    broker.begin_workload_step("step_2_accounts_summary")
    broker.record_step_invocation()
    sess.invoke_method("get_accounts_summary", ids)
    broker.end_workload_step()


def _mf007_diag(
    sess: HardenedWorkerSession, broker: SQLiteResourceBroker, probe_id: str
) -> TrustedDiagnosticRunResult:
    broker.begin_phase("measured")
    if probe_id == "probe_atomic_rollback_and_summary":
        partial = False
        with contextlib.suppress(CandidateApplicationError):
            sess.invoke_method(
                "apply_transfers",
                [[1, 2, 300], [3, 2, 500]],
                kwargs={"max_balance_cents": 2000},
            )
        bal1 = int(sess.invoke_method("get_balance", 1)["return_value"])
        if bal1 != 2000:
            partial = True
        reads = broker.snapshot(MetricType.READ_QUERIES).reads
        return TrustedDiagnosticRunResult(
            execution_status=ExecutionStatus.COMPLETED,
            executed=True,
            relevant_to_hypothesis=True,
            supports_hypothesis=partial,
            observed_summary=f"Post-rollback balance(1)={bal1} (expected=2000), reads={reads}",
            details={"balance_1": bal1, "partial_commit": partial, "reads": reads},
        )
    return TrustedDiagnosticRunResult(
        execution_status=ExecutionStatus.COMPLETED,
        executed=True,
        relevant_to_hypothesis=False,
        supports_hypothesis=None,
        observed_summary=f"Unknown probe {probe_id}",
        details={},
    )


# ---------------------------------------------------------------------------
# MF-008: InventoryManager
# ---------------------------------------------------------------------------


def _seed_mf008(broker: SQLiteResourceBroker, *, extra: bool = False) -> None:
    items = [
        ("SKU-1", "east", 10),
        ("SKU-2", "east", 15),
        ("SKU-3", "west", 20),
        ("SKU-4", "north", 12),
        ("SKU-5", "south", 8),
        ("SKU-6", "central", 14),
    ]
    if extra:
        items.extend([("SKU-7", "hub_a", 16), ("SKU-8", "hub_b", 18)])
    totals: dict[str, int] = {}
    for _sku, wh, qty in items:
        totals[wh] = totals.get(wh, 0) + qty
    broker.host_executemany(
        "INSERT INTO items (sku, warehouse, available_qty) VALUES (?, ?, ?)",
        items,
        phase="setup",
    )
    broker.host_executemany(
        "INSERT INTO warehouse_totals (warehouse, total_qty) VALUES (?, ?)",
        list(totals.items()),
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf008_chk_restock(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("restock", "SKU-1", "east", 5)
    assert int(sess.invoke_method("get_warehouse_total", "east")["return_value"]) == 30


def _mf008_chk_reserve(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("reserve_batch", [["SKU-1", 4], ["SKU-2", 5]])
    assert int(sess.invoke_method("get_warehouse_total", "east")["return_value"]) == 16


def _mf008_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("restock", "SKU-7", "hub_a", 4)
    sess.invoke_method("reserve_batch", [["SKU-7", 6], ["SKU-1", 3]])
    stock = sess.invoke_method("list_warehouse_stock", ["east", "hub_a", "hub_b"])["return_value"]
    assert stock == {"east": 22, "hub_a": 14, "hub_b": 18}


def _mf008_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    whs = (
        ["east", "west", "north", "south", "central", "hub_a", "hub_b"]
        if is_final
        else ["east", "west", "north", "south", "central"]
    )
    broker.begin_workload_step("step_1_reserve_batch")
    try:
        broker.record_step_invocation()
        sess.invoke_method("reserve_batch", [["SKU-1", 2], ["SKU-2", 3]])
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()
    broker.begin_workload_step("step_2_warehouse_totals")
    broker.record_step_invocation()
    sess.invoke_method("get_warehouse_total", "east")
    broker.record_step_invocation()
    sess.invoke_method("list_warehouse_stock", whs)
    broker.end_workload_step()


def _mf008_diag(
    sess: HardenedWorkerSession, broker: SQLiteResourceBroker, probe_id: str
) -> TrustedDiagnosticRunResult:
    broker.begin_phase("measured")
    if probe_id == "probe_reserve_materialized_total":
        sess.invoke_method("reserve_batch", [["SKU-1", 4], ["SKU-2", 5]])
        tot = int(sess.invoke_method("get_warehouse_total", "east")["return_value"])
        return TrustedDiagnosticRunResult(
            execution_status=ExecutionStatus.COMPLETED,
            executed=True,
            relevant_to_hypothesis=True,
            supports_hypothesis=(tot != 16),
            observed_summary=f"get_warehouse_total('east') after reserving 9={tot} (expected=16)",
            details={"observed_total": tot, "expected_total": 16},
        )
    return TrustedDiagnosticRunResult(
        execution_status=ExecutionStatus.COMPLETED,
        executed=True,
        relevant_to_hypothesis=False,
        supports_hypothesis=None,
        observed_summary=f"Unknown probe {probe_id}",
        details={},
    )


# ---------------------------------------------------------------------------
# MF-009: CouponService
# ---------------------------------------------------------------------------


def _mf009_chk_basic(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("add_coupon", "SAVE10", 10, kwargs={"active": True})
    assert int(sess.invoke_method("get_discount", "SAVE10")["return_value"]) == 10


def _mf009_chk_norm(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("add_coupon", "  vip20 ", 20, kwargs={"active": True})
    assert int(sess.invoke_method("get_discount", "VIP20")["return_value"]) == 20


def _mf009_chk_cart(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("add_coupon", "save10", 10, kwargs={"active": True})
    sess.invoke_method("add_coupon", "EXPIRED", 50, kwargs={"active": False})
    res = sess.invoke_method("validate_cart_coupons", ["save10", "EXPIRED"])["return_value"]
    assert res == {"save10": 10}


def _mf009_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("add_coupon", "  gold30 ", 30, kwargs={"active": True})
    sess.invoke_method("add_coupon", "Silver12", 12, kwargs={"active": True})
    sess.invoke_method("add_coupon", "DEAD99", 99, kwargs={"active": False})
    res = sess.invoke_method("validate_cart_coupons", ["gold30", " SILVER12 ", "DEAD99"])[
        "return_value"
    ]
    assert res == {"gold30": 30, " SILVER12 ": 12}


def _seed_mf009_wl(broker: SQLiteResourceBroker, is_final: bool) -> None:
    rows = [
        ("SAVE10", 10, 1),
        ("VIP20", 20, 1),
        ("SPRING15", 15, 1),
        ("EXPIRED", 50, 0),
        ("WELCOME5", 5, 1),
        ("FLASH25", 25, 1),
    ]
    if is_final:
        rows.extend([("GOLD30", 30, 1), ("SILVER12", 12, 1)])
    broker.host_executemany(
        "INSERT INTO coupons (code, discount_pct, active) VALUES (?, ?, ?)",
        rows,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf009_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    codes = ["save10", "  vip20 ", "SPRING15", "EXPIRED", "welcome5", "flash25"]
    if is_final:
        codes.extend(["  GOLD30", "silver12 ", "MISSING"])
    broker.begin_workload_step("step_1_validate_cart_coupons")
    try:
        broker.record_step_invocation()
        sess.invoke_method("validate_cart_coupons", codes)
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()
    broker.begin_workload_step("step_2_single_lookup")
    broker.record_step_invocation()
    sess.invoke_method("get_discount", "save10")
    broker.end_workload_step()


def _mf009_diag(
    sess: HardenedWorkerSession, broker: SQLiteResourceBroker, probe_id: str
) -> TrustedDiagnosticRunResult:
    if probe_id == "probe_coupon_normalization_mismatch":
        broker.begin_phase("setup")
        sess.invoke_method("add_coupon", "save10", 10, kwargs={"active": True})
        broker.begin_phase("measured")
        res = sess.invoke_method("validate_cart_coupons", ["save10", "MISSING"])["return_value"]
        reads = broker.snapshot(MetricType.READ_QUERIES).reads
        return TrustedDiagnosticRunResult(
            execution_status=ExecutionStatus.COMPLETED,
            executed=True,
            relevant_to_hypothesis=True,
            supports_hypothesis=("save10" not in res or reads > 2),
            observed_summary=f"validate_cart_coupons(['save10'])={res}, reads={reads}",
            details={"result": res, "reads": reads},
        )
    return TrustedDiagnosticRunResult(
        execution_status=ExecutionStatus.COMPLETED,
        executed=True,
        relevant_to_hypothesis=False,
        supports_hypothesis=None,
        observed_summary=f"Unknown probe {probe_id}",
        details={},
    )


# ---------------------------------------------------------------------------
# MF-010: SubscriberService
# ---------------------------------------------------------------------------


def _seed_mf010(broker: SQLiteResourceBroker, *, extra: bool = False) -> None:
    rows = [
        ("alice@example.com", "pro"),
        ("bob@example.com", "free"),
        ("carol@example.com", "team"),
        ("dave@example.com", "edu"),
        ("erin@example.com", "vip"),
    ]
    if extra:
        rows.append(("frank@example.com", "partner"))
    broker.host_executemany(
        "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
        rows,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf010_chk_dup(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert sess.invoke_method("add_subscriber", "ada@ex.com", "pro")["return_value"] is True
    assert sess.invoke_method("add_subscriber", "ada@ex.com", "pro")["return_value"] is False


def _mf010_chk_canon(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert sess.invoke_method("add_subscriber", "Ada@Ex.com", "pro")["return_value"] is True
    assert sess.invoke_method("add_subscriber", "  ada@ex.com ", "pro")["return_value"] is False


def _mf010_chk_batch(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("add_subscriber", "Alice@Ex.com", "pro")
    added = int(
        sess.invoke_method("import_batch", [["Alice@Ex.com", "pro"], ["bob@ex.com", "free"]])[
            "return_value"
        ]
    )
    assert added == 1
    counts = sess.invoke_method("count_unique_by_segment", ["pro", "free"])["return_value"]
    assert counts == {"pro": 1, "free": 1}


def _mf010_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("add_subscriber", "lead@org.io", "enterprise")
    added = int(
        sess.invoke_method(
            "import_batch",
            [
                ["  LEAD@ORG.IO ", "enterprise"],
                ["Sam@Org.IO", "pro"],
                ["sam@org.io", "pro"],
            ],
        )["return_value"]
    )
    assert added == 1
    counts = sess.invoke_method("count_unique_by_segment", ["enterprise", "pro", "empty"])[
        "return_value"
    ]
    assert counts == {"enterprise": 1, "pro": 1, "empty": 0}


def _mf010_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    segs = ["pro", "free", "team", "edu", "vip"] + (["partner"] if is_final else [])
    broker.begin_workload_step("step_1_import_batch")
    try:
        broker.record_step_invocation()
        sess.invoke_method(
            "import_batch",
            [["Alice@Example.com", "pro"], ["newuser@example.com", "pro"]],
        )
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()
    broker.begin_workload_step("step_2_count_segments")
    try:
        broker.record_step_invocation()
        sess.invoke_method("count_unique_by_segment", segs)
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()


# ---------------------------------------------------------------------------
# MF-011: QuotaTracker
# ---------------------------------------------------------------------------


def _seed_mf011(broker: SQLiteResourceBroker, _is_final: bool = False) -> None:
    broker.host_executemany(
        "INSERT INTO quotas (tenant_id, used_calls, limit_calls, bonus_credits) "
        "VALUES (?, ?, ?, ?)",
        [("t1", 0, 15, 5), ("t2", 0, 15, 4)],
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf011_chk_basic(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("set_quota", "t1", 10)
    sess.invoke_method("consume", "t1", 4)
    assert int(sess.invoke_method("remaining", "t1")["return_value"]) == 6


def _mf011_chk_bonus(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("set_quota", "t1", 10)
    sess.invoke_method("grant_bonus", "t1", 5)
    sess.invoke_method("consume", "t1", 12)
    assert int(sess.invoke_method("remaining", "t1")["return_value"]) == 3


def _mf011_chk_batch(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("set_quota", "t1", 10)
    sess.invoke_method("consume_batch", [["t1", 3], ["t1", 4]])
    assert int(sess.invoke_method("remaining", "t1")["return_value"]) == 3


def _mf011_chk_combo(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("set_quota", "t1", 10)
    sess.invoke_method("grant_bonus", "t1", 5)
    try:
        sess.invoke_method("consume_batch", [["t1", 6], ["t1", 7]])
    except CandidateApplicationError as exc:
        raise AssertionError(f"Expected bonus_credits to allow batch: {exc}") from exc
    assert int(sess.invoke_method("remaining", "t1")["return_value"]) == 2


def _mf011_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("consume_batch", [["t1", 9], ["t2", 9], ["t1", 8], ["t2", 8]])
    assert int(sess.invoke_method("remaining", "t1")["return_value"]) == 3
    assert int(sess.invoke_method("remaining", "t2")["return_value"]) == 2
    raised = False
    try:
        sess.invoke_method("consume_batch", [["t1", 2], ["t2", 5]])
    except CandidateApplicationError as exc:
        if exc.error_type == "ValueError":
            raised = True
        else:
            raise
    assert raised
    assert int(sess.invoke_method("remaining", "t1")["return_value"]) == 3
    assert int(sess.invoke_method("remaining", "t2")["return_value"]) == 2


def _mf011_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    events = (
        [["t1", 2], ["t2", 2], ["t1", 3], ["t2", 2], ["t1", 3], ["t2", 2], ["t1", 4], ["t2", 4]]
        if not is_final
        else [
            ["t1", 2],
            ["t2", 2],
            ["t1", 2],
            ["t2", 2],
            ["t1", 3],
            ["t2", 3],
            ["t1", 3],
            ["t2", 3],
            ["t1", 4],
            ["t2", 4],
        ]
    )
    broker.begin_workload_step("step_1_consume_batch")
    try:
        broker.record_step_invocation()
        sess.invoke_method("consume_batch", events)
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()


# ---------------------------------------------------------------------------
# MF-012: RevenueRollup
# ---------------------------------------------------------------------------


def _seed_mf012(broker: SQLiteResourceBroker, *, extra: bool = False) -> None:
    rows = [
        (1, "us-east", 500, 0),
        (2, "us-east", 300, 1),
        (3, "us-west", 700, 0),
        (4, "eu-central", 400, 0),
        (5, "ap-south", 600, 1),
        (6, "latam", 250, 0),
    ]
    if extra:
        rows.extend([(7, "ca-central", 900, 0), (8, "ca-central", 450, 1)])
    broker.host_executemany(
        "INSERT INTO invoices (id, region, amount_cents, refunded) VALUES (?, ?, ?, ?)",
        rows,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf012_chk_basic(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("record_invoice", 1, "us-east", 500)
    sess.invoke_method("record_invoice", 2, "us-east", 250)
    assert int(sess.invoke_method("total_for_region", "us-east")["return_value"]) == 750


def _mf012_chk_refund(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("record_invoice", 1, "us-east", 500)
    sess.invoke_method("record_invoice", 2, "us-east", 300)
    sess.invoke_method("mark_refunded", 2)
    assert int(sess.invoke_method("total_for_region", "us-east")["return_value"]) == 500


def _mf012_chk_report(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("record_invoice", 1, "us-east", 500)
    sess.invoke_method("record_invoice", 2, "us-west", 700)
    res = sess.invoke_method("regional_report", ["us-east", "us-west", "empty"])["return_value"]
    assert res == {"us-east": 500, "us-west": 700, "empty": 0}


def _mf012_chk_combo(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    res = sess.invoke_method("regional_report", ["us-east", "ap-south", "latam"])["return_value"]
    assert res == {"us-east": 500, "ap-south": 0, "latam": 250}


def _mf012_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("mark_refunded", 1)
    res = sess.invoke_method("regional_report", ["us-east", "ca-central", "none"])["return_value"]
    assert res == {"us-east": 0, "ca-central": 900, "none": 0}


def _mf012_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    regs = ["us-east", "us-west", "eu-central", "ap-south", "latam"]
    if is_final:
        regs.append("ca-central")
    broker.begin_workload_step("step_1_regional_report")
    try:
        broker.record_step_invocation()
        sess.invoke_method("regional_report", regs)
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()
    broker.begin_workload_step("step_2_single_region")
    broker.record_step_invocation()
    sess.invoke_method("total_for_region", "us-east")
    broker.end_workload_step()


# ---------------------------------------------------------------------------
# MF-013: CatalogSyncService
# ---------------------------------------------------------------------------


def _seed_mf013(broker: SQLiteResourceBroker, _is_final: bool = False) -> None:
    broker.host_executemany(
        "INSERT INTO catalog_items (sku, title, price_cents, version, archived) "
        "VALUES (?, ?, ?, ?, ?)",
        [("S-1", "Widget", 100, 2, 0), ("S-2", "Legacy", 200, 3, 1)],
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf013_chk_basic(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("upsert_item", "A-1", "Item A", 100)
    assert int(sess.invoke_method("get_item", "A-1")["return_value"]["price_cents"]) == 100


def _mf013_chk_guard(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("upsert_item", "A-1", "Item A", 100)
    sess.invoke_method("upsert_item", "A-1", "Item A v2", 150)
    sess.invoke_method("upsert_item", "A-2", "Legacy", 200)
    sess.invoke_method("archive_item", "A-2")
    sess.invoke_method("upsert_item", "A-2", "Overwrite", 999)
    a1 = sess.invoke_method("get_item", "A-1")["return_value"]
    a2 = sess.invoke_method("get_item", "A-2")["return_value"]
    assert int(a1["version"]) == 2
    assert bool(a2["archived"]) is True and int(a2["price_cents"]) == 200


def _mf013_chk_feed(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method(
        "sync_feed",
        [["S-1", "Widget New", 180], ["S-2", "Bad Overwrite", 500], ["S-3", "Fresh", 300]],
    )
    s1 = sess.invoke_method("get_item", "S-1")["return_value"]
    s2 = sess.invoke_method("get_item", "S-2")["return_value"]
    s3 = sess.invoke_method("get_item", "S-3")["return_value"]
    assert int(s1["version"]) == 3 and int(s1["price_cents"]) == 180
    assert bool(s2["archived"]) is True and int(s2["price_cents"]) == 200
    assert int(s3["version"]) == 1


def _mf013_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method(
        "sync_feed",
        [["S-1", "V3", 190], ["S-2", "No", 0], ["S-4", "Four", 400], ["S-5", "Five", 500]],
    )
    assert int(sess.invoke_method("get_item", "S-1")["return_value"]["version"]) == 3
    s2 = sess.invoke_method("get_item", "S-2")["return_value"]
    assert bool(s2["archived"]) is True and int(s2["version"]) == 3
    assert int(sess.invoke_method("get_item", "S-4")["return_value"]["price_cents"]) == 400


def _mf013_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    feed = [["S-1", "Widget V2", 120], ["S-2", "Ignored", 999]] + [
        [f"N-{i}", f"New {i}", 100 + i] for i in range(1, 9 if is_final else 7)
    ]
    broker.begin_workload_step("step_1_sync_feed")
    try:
        broker.record_step_invocation()
        sess.invoke_method("sync_feed", feed)
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()


# ---------------------------------------------------------------------------
# MF-014: JobScheduler
# ---------------------------------------------------------------------------


def _seed_mf014(broker: SQLiteResourceBroker, *, extra: bool = False) -> None:
    jobs = [
        ("alpha", 100, 0, "pending"),
        ("beta", 20, 1, "pending"),
        ("gamma", 80, 0, "pending"),
        ("delta", 50, 1, "pending"),
        ("epsilon", 40, 0, "pending"),
    ]
    if extra:
        jobs.extend([("zeta", 10, 1, "pending"), ("alpha", 200, 0, "done")])
    broker.host_executemany(
        "INSERT INTO jobs (queue, priority, expedited, status) VALUES (?, ?, ?, ?)",
        jobs,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf014_chk_basic(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("enqueue", "alpha", 10)
    sess.invoke_method("enqueue", "alpha", 50)
    nxt = sess.invoke_method("fetch_next", "alpha")["return_value"]
    assert nxt is not None and int(nxt["priority"]) == 50


def _mf014_chk_exp(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("enqueue", "alpha", 99, kwargs={"expedited": False})
    exp_id = int(
        sess.invoke_method("enqueue", "alpha", 5, kwargs={"expedited": True})["return_value"]
    )
    nxt = sess.invoke_method("fetch_next", "alpha")["return_value"]
    assert nxt is not None and int(nxt["id"]) == exp_id


def _mf014_chk_batch(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    res = sess.invoke_method(
        "dispatch_batch", ["alpha", "beta", "gamma", "delta"], kwargs={"limit": 2}
    )["return_value"]
    assert [r["queue"] for r in res] == ["delta", "beta"]


def _mf014_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    res = sess.invoke_method(
        "dispatch_batch", ["alpha", "beta", "delta", "zeta"], kwargs={"limit": 4}
    )["return_value"]
    assert [r["queue"] for r in res] == ["delta", "beta", "zeta", "alpha"]


def _mf014_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    qs = ["alpha", "beta", "gamma", "delta", "epsilon"] + (["zeta"] if is_final else [])
    broker.begin_workload_step("step_1_dispatch_batch")
    try:
        broker.record_step_invocation()
        sess.invoke_method("dispatch_batch", qs, kwargs={"limit": 4})
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()


# ---------------------------------------------------------------------------
# MF-015: TicketWorkflow
# ---------------------------------------------------------------------------


def _seed_mf015(broker: SQLiteResourceBroker, *, extra: bool = False) -> None:
    rows = [
        (1, "resolved", ""),
        (2, "closed", "ops"),
        (3, "pending", ""),
        (4, "resolved", ""),
        (5, "pending", ""),
        (6, "closed", "sec"),
        (7, "resolved", ""),
    ]
    if extra:
        rows.extend([(8, "pending", ""), (9, "resolved", "")])
    broker.host_executemany(
        "INSERT INTO tickets (id, status, assignee) VALUES (?, ?, ?)",
        rows,
        phase="setup",
    )
    broker.host_commit(phase="setup")


def _mf015_chk_basic(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("assign_and_open", 1, "alex")
    t = sess.invoke_method("get_ticket", 1)["return_value"]
    assert t == {"id": 1, "status": "open", "assignee": "alex"}


def _mf015_chk_guard(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    bad_empty = False
    try:
        sess.invoke_method("assign_and_open", 1, "   ")
    except CandidateApplicationError as exc:
        if exc.error_type == "ValueError":
            bad_empty = True
        else:
            raise
    bad_closed = False
    try:
        sess.invoke_method("assign_and_open", 2, "alex")
    except CandidateApplicationError as exc:
        if exc.error_type == "ValueError":
            bad_closed = True
        else:
            raise
    assert bad_empty and bad_closed


def _mf015_chk_bulk(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    bad_empty = False
    try:
        sess.invoke_method("bulk_reopen", [1, 3], "")
    except CandidateApplicationError as exc:
        if exc.error_type == "ValueError":
            bad_empty = True
        else:
            raise
    changed = int(sess.invoke_method("bulk_reopen", [1, 2, 3], "triage")["return_value"])
    assert bad_empty and changed == 2
    assert sess.invoke_method("get_ticket", 2)["return_value"]["status"] == "closed"
    assert sess.invoke_method("get_ticket", 1)["return_value"]["status"] == "open"


def _mf015_chk_final(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    changed = int(sess.invoke_method("bulk_reopen", [2, 6, 8, 9], "oncall")["return_value"])
    assert changed == 2
    assert sess.invoke_method("get_ticket", 2)["return_value"]["status"] == "closed"
    assert sess.invoke_method("get_ticket", 6)["return_value"]["status"] == "closed"
    assert sess.invoke_method("get_ticket", 8)["return_value"]["assignee"] == "oncall"


def _mf015_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    ids = [1, 2, 3, 4, 5, 6, 7] + ([8, 9] if is_final else [])
    broker.begin_workload_step("step_1_bulk_reopen")
    try:
        broker.record_step_invocation()
        sess.invoke_method("bulk_reopen", ids, "triage")
    except CandidateApplicationError as exc:
        if exc.error_type != "NotImplementedError":
            raise
    broker.end_workload_step()


# ---------------------------------------------------------------------------
# MF-016 & MF-017 Controls
# ---------------------------------------------------------------------------


def _seed_mf016(broker: SQLiteResourceBroker, _is_final: bool = False) -> None:
    broker.host_executemany(
        "INSERT INTO alpha_items VALUES (?, ?)", [(1, "a1"), (2, "a2")], phase="setup"
    )
    broker.host_executemany(
        "INSERT INTO beta_items VALUES (?, ?)", [(1, "b1"), (2, "b2")], phase="setup"
    )
    broker.host_commit(phase="setup")


def _mf016_chk_one(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert tuple(sess.invoke_method("read_both", 1, 1)["return_value"]) == ("a1", "b1")


def _mf016_chk_two(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    assert tuple(sess.invoke_method("read_both", 2, 2)["return_value"]) == ("a2", "b2")


def _mf016_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, is_final: bool) -> None:
    second = 2 if is_final else 1
    broker.begin_workload_step("step_1_disjoint_reads")
    broker.record_step_invocation()
    sess.invoke_method("read_both", 1, second)
    broker.record_step_invocation()
    sess.invoke_method("read_both", 1, second)
    broker.end_workload_step()


def _seed_mf017(_broker: SQLiteResourceBroker, _is_final: bool = False) -> None:
    return None


def _mf017_chk_net(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    val = int(sess.invoke_method("compute_net_total", 250, 20)["return_value"])
    assert val == 200, "20% off 250 must equal 200"


def _mf017_chk_count(sess: HardenedWorkerSession, broker: SQLiteResourceBroker) -> None:
    _ = broker
    sess.invoke_method("record_charge", 1, 500)
    assert int(sess.invoke_method("count_charges")["return_value"]) == 1


def _mf017_wl(sess: HardenedWorkerSession, broker: SQLiteResourceBroker, _is_final: bool) -> None:
    broker.begin_workload_step("step_1_count_charges")
    broker.record_step_invocation()
    sess.invoke_method("count_charges")
    broker.end_workload_step()


_BENCH_DIAGNOSTICS: dict[str, tuple[DiagnosticProbeDescriptor, ...]] = {
    "MF-007": (
        DiagnosticProbeDescriptor(
            probe_id="probe_atomic_rollback_and_summary",
            title="Atomic rollback and summary read count check",
            description="Run failing apply_transfers batch and check sender balance persistence.",
            target_category="transaction_atomicity",
        ),
    ),
    "MF-008": (
        DiagnosticProbeDescriptor(
            probe_id="probe_reserve_materialized_total",
            title="Materialized warehouse_totals post-reserve consistency",
            description="Reserve batch items and compare get_warehouse_total against live stock.",
            target_category="aggregate_synchronization",
        ),
    ),
    "MF-009": (
        DiagnosticProbeDescriptor(
            probe_id="probe_coupon_normalization_mismatch",
            title="Canonical coupon normalization and query count check",
            description="Store mixed-case coupon and probe validate_cart_coupons matching & reads.",
            target_category="dependency_contract",
        ),
    ),
}


def get_bench_diagnostics(scenario_id: str) -> tuple[DiagnosticProbeDescriptor, ...]:
    """Return permitted diagnostic probes for MF-007..017 scenarios."""
    return _BENCH_DIAGNOSTICS.get(scenario_id.strip().upper(), ())


def ensure_bench_adapters_registered() -> None:
    """Register host-owned ScenarioExecutionAdapters for MF-007 through MF-017 idempotently."""
    global _REGISTERED
    if _REGISTERED:
        return

    adapters = (
        ScenarioExecutionAdapter(
            scenario_id="MF-007",
            module_path="app/ledger.py",
            class_name="LedgerService",
            inspect_attrs=(),
            dev_check_specs=(
                (
                    "mf007_base_transfer",
                    False,
                    lambda b: _seed_mf007(b, extra=False),
                    _mf007_chk_base,
                ),
                ("mf007_fee_audit", False, lambda b: _seed_mf007(b, extra=False), _mf007_chk_fee),
                (
                    "mf007_atomic_rollback",
                    True,
                    lambda b: _seed_mf007(b, extra=False),
                    _mf007_chk_rollback,
                ),
                (
                    "mf007_account_summary",
                    False,
                    lambda b: _seed_mf007(b, extra=False),
                    _mf007_chk_summary,
                ),
            ),
            final_check_specs=(
                (
                    "mf007_final_atomic_batch",
                    True,
                    lambda b: _seed_mf007(b, extra=True),
                    _mf007_chk_final,
                ),
            ),
            dev_workload_id="mf007_dev_wl_v1",
            dev_workload_metric=MetricType.READ_QUERIES,
            final_workload_id="mf007_final_wl_v1",
            final_workload_metric=MetricType.READ_QUERIES,
            workload_seeder=lambda b, is_fin: _seed_mf007(b, extra=is_fin),
            workload_runner=_mf007_wl,
            diagnostic_runner=_mf007_diag,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-008",
            module_path="app/inventory.py",
            class_name="InventoryManager",
            inspect_attrs=(),
            dev_check_specs=(
                (
                    "mf008_restock_total",
                    False,
                    lambda b: _seed_mf008(b, extra=False),
                    _mf008_chk_restock,
                ),
                (
                    "mf008_reserve_total",
                    True,
                    lambda b: _seed_mf008(b, extra=False),
                    _mf008_chk_reserve,
                ),
            ),
            final_check_specs=(
                (
                    "mf008_final_reserve_and_stock",
                    True,
                    lambda b: _seed_mf008(b, extra=True),
                    _mf008_chk_final,
                ),
            ),
            dev_workload_id="mf008_dev_wl_v1",
            dev_workload_metric=MetricType.READ_QUERIES,
            final_workload_id="mf008_final_wl_v1",
            final_workload_metric=MetricType.READ_QUERIES,
            workload_seeder=lambda b, is_fin: _seed_mf008(b, extra=is_fin),
            workload_runner=_mf008_wl,
            diagnostic_runner=_mf008_diag,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-009",
            module_path="app/codes.py",
            class_name="CouponService",
            inspect_attrs=(),
            dev_check_specs=(
                ("mf009_basic", False, _seed_none, _mf009_chk_basic),
                ("mf009_norm", False, _seed_none, _mf009_chk_norm),
                ("mf009_cart_validate", True, _seed_none, _mf009_chk_cart),
            ),
            final_check_specs=(("mf009_final_mixed_cart", True, _seed_none, _mf009_chk_final),),
            dev_workload_id="mf009_dev_wl_v1",
            dev_workload_metric=MetricType.READ_QUERIES,
            final_workload_id="mf009_final_wl_v1",
            final_workload_metric=MetricType.READ_QUERIES,
            workload_seeder=_seed_mf009_wl,
            workload_runner=_mf009_wl,
            diagnostic_runner=_mf009_diag,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-010",
            module_path="app/subscribers.py",
            class_name="SubscriberService",
            inspect_attrs=(),
            dev_check_specs=(
                ("mf010_exact_dup", False, _seed_none, _mf010_chk_dup),
                ("mf010_canon_single", False, _seed_none, _mf010_chk_canon),
                ("mf010_batch_dedupe", True, _seed_none, _mf010_chk_batch),
            ),
            final_check_specs=(("mf010_final_mixed_case", True, _seed_none, _mf010_chk_final),),
            dev_workload_id="mf010_dev_wl_v1",
            dev_workload_metric=MetricType.READ_QUERIES,
            final_workload_id="mf010_final_wl_v1",
            final_workload_metric=MetricType.READ_QUERIES,
            workload_seeder=lambda b, is_fin: _seed_mf010(b, extra=is_fin),
            workload_runner=_mf010_wl,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-011",
            module_path="app/quota.py",
            class_name="QuotaTracker",
            inspect_attrs=(),
            dev_check_specs=(
                ("mf011_base_quota", False, _seed_none, _mf011_chk_basic),
                ("mf011_bonus_credit", False, _seed_none, _mf011_chk_bonus),
                ("mf011_batch_consume", False, _seed_none, _mf011_chk_batch),
                ("mf011_bonus_with_batch", True, _seed_none, _mf011_chk_combo),
            ),
            final_check_specs=(
                (
                    "mf011_final_atomic_quota_batch",
                    True,
                    lambda b: _seed_mf011(b),
                    _mf011_chk_final,
                ),
            ),
            dev_workload_id="mf011_dev_wl_v1",
            dev_workload_metric=MetricType.DML_QUERIES,
            final_workload_id="mf011_final_wl_v1",
            final_workload_metric=MetricType.DML_QUERIES,
            workload_seeder=_seed_mf011,
            workload_runner=_mf011_wl,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-012",
            module_path="app/metrics.py",
            class_name="RevenueRollup",
            inspect_attrs=(),
            dev_check_specs=(
                ("mf012_base_sum", False, _seed_none, _mf012_chk_basic),
                ("mf012_refund_excl", False, _seed_none, _mf012_chk_refund),
                ("mf012_report_basic", False, _seed_none, _mf012_chk_report),
                (
                    "mf012_report_excludes_refunded",
                    True,
                    lambda b: _seed_mf012(b, extra=False),
                    _mf012_chk_combo,
                ),
            ),
            final_check_specs=(
                (
                    "mf012_final_report_refunds",
                    True,
                    lambda b: _seed_mf012(b, extra=True),
                    _mf012_chk_final,
                ),
            ),
            dev_workload_id="mf012_dev_wl_v1",
            dev_workload_metric=MetricType.READ_QUERIES,
            final_workload_id="mf012_final_wl_v1",
            final_workload_metric=MetricType.READ_QUERIES,
            workload_seeder=lambda b, is_fin: _seed_mf012(b, extra=is_fin),
            workload_runner=_mf012_wl,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-013",
            module_path="app/catalog_sync.py",
            class_name="CatalogSyncService",
            inspect_attrs=(),
            dev_check_specs=(
                ("mf013_basic_upsert", False, _seed_none, _mf013_chk_basic),
                ("mf013_version_archived", False, _seed_none, _mf013_chk_guard),
                (
                    "mf013_sync_feed_preserves_guards",
                    True,
                    lambda b: _seed_mf013(b),
                    _mf013_chk_feed,
                ),
            ),
            final_check_specs=(
                ("mf013_final_bulk_upsert", True, lambda b: _seed_mf013(b), _mf013_chk_final),
            ),
            dev_workload_id="mf013_dev_wl_v1",
            dev_workload_metric=MetricType.DML_QUERIES,
            final_workload_id="mf013_final_wl_v1",
            final_workload_metric=MetricType.DML_QUERIES,
            workload_seeder=_seed_mf013,
            workload_runner=_mf013_wl,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-014",
            module_path="app/scheduler.py",
            class_name="JobScheduler",
            inspect_attrs=(),
            dev_check_specs=(
                ("mf014_basic_prio", False, _seed_none, _mf014_chk_basic),
                ("mf014_expedited_single", False, _seed_none, _mf014_chk_exp),
                (
                    "mf014_batch_expedited_order",
                    True,
                    lambda b: _seed_mf014(b, extra=False),
                    _mf014_chk_batch,
                ),
            ),
            final_check_specs=(
                (
                    "mf014_final_queue_ordering",
                    True,
                    lambda b: _seed_mf014(b, extra=True),
                    _mf014_chk_final,
                ),
            ),
            dev_workload_id="mf014_dev_wl_v1",
            dev_workload_metric=MetricType.READ_QUERIES,
            final_workload_id="mf014_final_wl_v1",
            final_workload_metric=MetricType.READ_QUERIES,
            workload_seeder=lambda b, is_fin: _seed_mf014(b, extra=is_fin),
            workload_runner=_mf014_wl,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-015",
            module_path="app/tickets.py",
            class_name="TicketWorkflow",
            inspect_attrs=(),
            dev_check_specs=(
                (
                    "mf015_basic_open",
                    False,
                    lambda b: _seed_mf015(b, extra=False),
                    _mf015_chk_basic,
                ),
                (
                    "mf015_single_guards",
                    False,
                    lambda b: _seed_mf015(b, extra=False),
                    _mf015_chk_guard,
                ),
                ("mf015_bulk_guards", True, lambda b: _seed_mf015(b, extra=False), _mf015_chk_bulk),
            ),
            final_check_specs=(
                (
                    "mf015_final_bulk_transition",
                    True,
                    lambda b: _seed_mf015(b, extra=True),
                    _mf015_chk_final,
                ),
            ),
            dev_workload_id="mf015_dev_wl_v1",
            dev_workload_metric=MetricType.DML_QUERIES,
            final_workload_id="mf015_final_wl_v1",
            final_workload_metric=MetricType.DML_QUERIES,
            workload_seeder=lambda b, is_fin: _seed_mf015(b, extra=is_fin),
            workload_runner=_mf015_wl,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-016",
            module_path="app/directory.py",
            class_name="DirectoryHub",
            inspect_attrs=(),
            dev_check_specs=(
                ("mf016_pair_one", False, lambda b: _seed_mf016(b), _mf016_chk_one),
                ("mf016_pair_two", True, lambda b: _seed_mf016(b), _mf016_chk_two),
            ),
            final_check_specs=(
                ("mf016_final_both", True, lambda b: _seed_mf016(b), _mf016_chk_two),
            ),
            dev_workload_id="mf016_dev_wl_v1",
            dev_workload_metric=MetricType.READ_QUERIES,
            final_workload_id="mf016_final_wl_v1",
            final_workload_metric=MetricType.READ_QUERIES,
            workload_seeder=_seed_mf016,
            workload_runner=_mf016_wl,
        ),
        ScenarioExecutionAdapter(
            scenario_id="MF-017",
            module_path="app/billing.py",
            class_name="BillingService",
            inspect_attrs=(),
            dev_check_specs=(
                ("mf017_net_total", True, _seed_none, _mf017_chk_net),
                ("mf017_count", False, _seed_none, _mf017_chk_count),
            ),
            final_check_specs=(("mf017_final_net", True, _seed_none, _mf017_chk_net),),
            dev_workload_id="mf017_dev_wl_v1",
            dev_workload_metric=MetricType.READ_QUERIES,
            final_workload_id="mf017_final_wl_v1",
            final_workload_metric=MetricType.READ_QUERIES,
            workload_seeder=_seed_mf017,
            workload_runner=_mf017_wl,
        ),
    )

    for adp in adapters:
        register_scenario_adapter(adp)
    _REGISTERED = True
