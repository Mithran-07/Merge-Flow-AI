"""Twelve brand-new controlled MergeFlow-Bench integration tasks (MF-007 through MF-018)."""

from __future__ import annotations

import contextlib
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from mergeflow.bench.models import (
    BenchScenarioClassification,
    DatasetSplit,
    WorkloadSpecRecord,
)
from mergeflow.evaluation.correctness import (
    CheckDefinition,
    ScenarioSpec,
    WorkloadDefinition,
    load_snapshot_module,
)
from mergeflow.evaluation.query_counter import QueryCounter
from mergeflow.models import (
    CandidatePatch,
    CandidateStaticMetadata,
    MetricType,
    RevisionRole,
)
from mergeflow.repository.workspace import compute_unified_diff
from mergeflow.verification.gate import compute_patch_hash


@dataclass(frozen=True)
class ExtraBenchmarkTaskBundle:
    """Complete internal specification for a CP5 MergeFlow-Bench scenario."""

    scenario: ScenarioSpec
    task_family: str
    difficulty_label: str
    dataset_split: DatasetSplit
    benchmark_classification: BenchScenarioClassification
    workload_spec: WorkloadSpecRecord
    is_repair_eligible: bool
    is_negative_control: bool
    author_exposure_note: str
    known_limitations: tuple[str, ...]
    execution_adapter_name: str
    positive_candidate_ids: tuple[str, ...] = ()
    negative_candidate_ids: tuple[str, ...] = ()


def _make_candidate(
    *,
    candidate_id: str,
    scenario_id: str,
    strategy_family: str,
    operation_kind: str,
    hypothesis: str,
    rel_path: str,
    xy_files: dict[str, str],
    patched_source: str,
) -> CandidatePatch:
    patched_files = dict(xy_files)
    patched_files[rel_path] = patched_source
    diff = compute_unified_diff(xy_files, patched_files)
    return CandidatePatch(
        metadata=CandidateStaticMetadata(
            candidate_id=candidate_id,
            scenario_id=scenario_id,
            starting_revision=RevisionRole.COMBINED,
            strategy_family=strategy_family,
            operation_kind=operation_kind,
            hypothesis=hypothesis,
            modified_files=(rel_path,),
            patch_hash=compute_patch_hash(diff),
        ),
        patch_diff=diff,
    )


# ---------------------------------------------------------------------------
# MF-007 (calibration): Transaction Atomicity & Batched Ledger Summary
# ---------------------------------------------------------------------------

_MF007_BASE = '''"""Account ledger transfer service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS accounts (
            id INTEGER PRIMARY KEY,
            owner TEXT NOT NULL,
            balance_cents INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS transfer_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_id INTEGER NOT NULL,
            to_id INTEGER NOT NULL,
            amount_cents INTEGER NOT NULL,
            fee_cents INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.commit()


class LedgerService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_balance(self, account_id: int) -> int:
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        if row is None:
            raise KeyError(account_id)
        return int(row[0])

    def debit_sender(self, from_id: int, to_id: int, amount_cents: int) -> int:
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (from_id,),
        ).fetchone()
        if row is None or int(row[0]) < amount_cents:
            raise ValueError("Insufficient funds")
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents - ? WHERE id = ?",
            (amount_cents, from_id),
        )
        self.conn.execute(
            "INSERT INTO transfer_log (from_id, to_id, amount_cents, fee_cents) "
            "VALUES (?, ?, ?, 0)",
            (from_id, to_id, amount_cents),
        )
        return 0

    def transfer(self, from_id: int, to_id: int, amount_cents: int) -> None:
        self.debit_sender(from_id, to_id, amount_cents)
        self.credit_recipient(to_id, amount_cents)
        self.conn.commit()

    def credit_recipient(
        self,
        to_id: int,
        amount_cents: int,
        max_balance_cents: int | None = None,
    ) -> None:
        _ = max_balance_cents
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (to_id,),
        ).fetchone()
        if row is None:
            raise KeyError(to_id)
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents + ? WHERE id = ?",
            (amount_cents, to_id),
        )

    def get_accounts_summary(self, account_ids: list[int]) -> list[dict[str, object]]:
        if not account_ids:
            return []
        placeholders = ", ".join("?" for _ in account_ids)
        rows = self.conn.execute(
            f"SELECT id, owner, balance_cents FROM accounts "
            f"WHERE id IN ({placeholders}) ORDER BY id",
            tuple(account_ids),
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "owner": str(r[1]),
                "balance_cents": int(r[2]),
                "transfer_count": 0,
            }
            for r in rows
        ]
'''

_MF007_BRANCH_X = _MF007_BASE.replace(
    """    def debit_sender(self, from_id: int, to_id: int, amount_cents: int) -> int:
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (from_id,),
        ).fetchone()
        if row is None or int(row[0]) < amount_cents:
            raise ValueError("Insufficient funds")
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents - ? WHERE id = ?",
            (amount_cents, from_id),
        )
        self.conn.execute(
            "INSERT INTO transfer_log (from_id, to_id, amount_cents, fee_cents) "
            "VALUES (?, ?, ?, 0)",
            (from_id, to_id, amount_cents),
        )
        return 0""",
    """    def debit_sender(self, from_id: int, to_id: int, amount_cents: int) -> int:
        fee_cents = 25
        total_debit = amount_cents + fee_cents
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (from_id,),
        ).fetchone()
        if row is None or int(row[0]) < total_debit:
            raise ValueError("Insufficient funds for transfer + fee")
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents - ? WHERE id = ?",
            (total_debit, from_id),
        )
        self.conn.execute(
            "INSERT INTO transfer_log (from_id, to_id, amount_cents, fee_cents) "
            "VALUES (?, ?, ?, ?)",
            (from_id, to_id, amount_cents, fee_cents),
        )
        self.conn.commit()
        return fee_cents""",
)

_MF007_BRANCH_Y = _MF007_BASE.replace(
    """    def credit_recipient(
        self,
        to_id: int,
        amount_cents: int,
        max_balance_cents: int | None = None,
    ) -> None:
        _ = max_balance_cents
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (to_id,),
        ).fetchone()
        if row is None:
            raise KeyError(to_id)
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents + ? WHERE id = ?",
            (amount_cents, to_id),
        )

    def get_accounts_summary(self, account_ids: list[int]) -> list[dict[str, object]]:
        if not account_ids:
            return []
        placeholders = ", ".join("?" for _ in account_ids)
        rows = self.conn.execute(
            f"SELECT id, owner, balance_cents FROM accounts "
            f"WHERE id IN ({placeholders}) ORDER BY id",
            tuple(account_ids),
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "owner": str(r[1]),
                "balance_cents": int(r[2]),
                "transfer_count": 0,
            }
            for r in rows
        ]""",
    """    def credit_recipient(
        self,
        to_id: int,
        amount_cents: int,
        max_balance_cents: int | None = None,
    ) -> None:
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (to_id,),
        ).fetchone()
        if row is None:
            raise KeyError(to_id)
        if max_balance_cents is not None and int(row[0]) + amount_cents > max_balance_cents:
            raise ValueError("Recipient balance cap exceeded")
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents + ? WHERE id = ?",
            (amount_cents, to_id),
        )

    def apply_transfers(
        self,
        transfers: list[tuple[int, int, int]],
        *,
        max_balance_cents: int | None = None,
    ) -> None:
        try:
            for from_id, to_id, amount_cents in transfers:
                self.debit_sender(from_id, to_id, amount_cents)
                self.credit_recipient(to_id, amount_cents, max_balance_cents=max_balance_cents)
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def get_accounts_summary(self, account_ids: list[int]) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for aid in sorted(account_ids):
            acc = self.conn.execute(
                "SELECT id, owner, balance_cents FROM accounts WHERE id = ?",
                (aid,),
            ).fetchone()
            if acc is None:
                continue
            cnt = self.conn.execute(
                "SELECT COUNT(*) FROM transfer_log WHERE from_id = ?",
                (aid,),
            ).fetchone()
            out.append(
                {
                    "id": int(acc[0]),
                    "owner": str(acc[1]),
                    "balance_cents": int(acc[2]),
                    "transfer_count": int(cnt[0]) if cnt else 0,
                }
            )
        return out""",
)

_MF007_XY = _MF007_BRANCH_Y.replace(
    """    def debit_sender(self, from_id: int, to_id: int, amount_cents: int) -> int:
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (from_id,),
        ).fetchone()
        if row is None or int(row[0]) < amount_cents:
            raise ValueError("Insufficient funds")
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents - ? WHERE id = ?",
            (amount_cents, from_id),
        )
        self.conn.execute(
            "INSERT INTO transfer_log (from_id, to_id, amount_cents, fee_cents) "
            "VALUES (?, ?, ?, 0)",
            (from_id, to_id, amount_cents),
        )
        return 0""",
    """    def debit_sender(self, from_id: int, to_id: int, amount_cents: int) -> int:
        fee_cents = 25
        total_debit = amount_cents + fee_cents
        row = self.conn.execute(
            "SELECT balance_cents FROM accounts WHERE id = ?",
            (from_id,),
        ).fetchone()
        if row is None or int(row[0]) < total_debit:
            raise ValueError("Insufficient funds for transfer + fee")
        self.conn.execute(
            "UPDATE accounts SET balance_cents = balance_cents - ? WHERE id = ?",
            (total_debit, from_id),
        )
        self.conn.execute(
            "INSERT INTO transfer_log (from_id, to_id, amount_cents, fee_cents) "
            "VALUES (?, ?, ?, ?)",
            (from_id, to_id, amount_cents, fee_cents),
        )
        self.conn.commit()
        return fee_cents""",
)


def _mf007_seed(conn: sqlite3.Connection, *, extra: bool = False) -> None:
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
    conn.executemany(
        "INSERT INTO accounts (id, owner, balance_cents) VALUES (?, ?, ?)",
        rows,
    )
    conn.commit()


def _mf007_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/ledger.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf007_seed(conn, extra=final)
    svc = mod.LedgerService(conn)
    ids = [1, 2, 3, 4, 5, 6, 7, 8] if final else [1, 2, 3, 4, 5, 6]
    counter.begin_phase("measured")
    svc.transfer(1, 2, 400)
    svc.get_accounts_summary(ids)


def _build_mf007() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/ledger.py": _MF007_XY}
    ref_src = _MF007_XY.replace(
        "        self.conn.commit()\n        return fee_cents", "        return fee_cents"
    ).replace(
        """    def get_accounts_summary(self, account_ids: list[int]) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for aid in sorted(account_ids):
            acc = self.conn.execute(
                "SELECT id, owner, balance_cents FROM accounts WHERE id = ?",
                (aid,),
            ).fetchone()
            if acc is None:
                continue
            cnt = self.conn.execute(
                "SELECT COUNT(*) FROM transfer_log WHERE from_id = ?",
                (aid,),
            ).fetchone()
            out.append(
                {
                    "id": int(acc[0]),
                    "owner": str(acc[1]),
                    "balance_cents": int(acc[2]),
                    "transfer_count": int(cnt[0]) if cnt else 0,
                }
            )
        return out""",
        """    def get_accounts_summary(self, account_ids: list[int]) -> list[dict[str, object]]:
        if not account_ids:
            return []
        placeholders = ", ".join("?" for _ in account_ids)
        rows = self.conn.execute(
            f"SELECT id, owner, balance_cents FROM accounts "
            f"WHERE id IN ({placeholders}) ORDER BY id",
            tuple(account_ids),
        ).fetchall()
        cnt_rows = self.conn.execute(
            f"SELECT from_id, COUNT(*) FROM transfer_log "
            f"WHERE from_id IN ({placeholders}) GROUP BY from_id",
            tuple(account_ids),
        ).fetchall()
        counts = {int(r[0]): int(r[1]) for r in cnt_rows}
        return [
            {
                "id": int(r[0]),
                "owner": str(r[1]),
                "balance_cents": int(r[2]),
                "transfer_count": counts.get(int(r[0]), 0),
            }
            for r in rows
        ]""",
    )
    neg_slow = _MF007_XY.replace(
        "        self.conn.commit()\n        return fee_cents", "        return fee_cents"
    )
    neg_broken = ref_src.replace(
        "        return fee_cents", "        self.conn.commit()\n        return fee_cents", 1
    )

    c_ref = _make_candidate(
        candidate_id="MF-007-REF",
        scenario_id="MF-007",
        strategy_family="atomic_transaction_and_batch_summary",
        operation_kind="atomic_defer_commit_and_batched_summary",
        hypothesis="Remove premature commit from debit_sender and batch account summaries.",
        rel_path="app/ledger.py",
        xy_files=xy_files,
        patched_source=ref_src,
    )
    c_slow = _make_candidate(
        candidate_id="MF-007-NEG-SLOW",
        scenario_id="MF-007",
        strategy_family="atomic_without_batching",
        operation_kind="atomic_defer_commit_only",
        hypothesis="Fix transaction atomicity but keep N+1 summary loop.",
        rel_path="app/ledger.py",
        xy_files=xy_files,
        patched_source=neg_slow,
    )
    c_brk = _make_candidate(
        candidate_id="MF-007-NEG-BROKEN",
        scenario_id="MF-007",
        strategy_family="batch_summary_without_atomicity",
        operation_kind="batched_summary_only",
        hypothesis="Batch summary reads while keeping premature debit commit.",
        rel_path="app/ledger.py",
        xy_files=xy_files,
        patched_source=neg_broken,
    )

    def _chk_base(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/ledger.py")
        mod.init_schema(conn)
        _mf007_seed(conn)
        svc = mod.LedgerService(conn)
        svc.transfer(1, 2, 300)
        assert svc.get_balance(2) == 1800

    def _chk_fee(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/ledger.py")
        mod.init_schema(conn)
        _mf007_seed(conn)
        svc = mod.LedgerService(conn)
        svc.transfer(1, 2, 300)
        assert svc.get_balance(1) == 1675
        row = conn.execute("SELECT fee_cents FROM transfer_log WHERE from_id = 1").fetchone()
        assert row is not None and int(row[0]) == 25

    def _chk_rollback(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/ledger.py")
        mod.init_schema(conn)
        _mf007_seed(conn)
        svc = mod.LedgerService(conn)
        raised = False
        try:
            svc.apply_transfers([(1, 2, 300), (3, 2, 500)], max_balance_cents=2000)
        except ValueError:
            raised = True
        assert raised
        assert svc.get_balance(1) == 2000
        assert svc.get_balance(2) == 1500
        cnt = int(conn.execute("SELECT COUNT(*) FROM transfer_log").fetchone()[0])
        assert cnt == 0

    def _chk_summary(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/ledger.py")
        mod.init_schema(conn)
        _mf007_seed(conn)
        svc = mod.LedgerService(conn)
        svc.apply_transfers([(1, 2, 200)], max_balance_cents=5000)
        summ = {r["id"]: r for r in svc.get_accounts_summary([1, 2, 3])}
        assert summ[1]["transfer_count"] == 1
        assert summ[2]["balance_cents"] == 1700

    def _chk_final_atomic_batch(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/ledger.py")
        mod.init_schema(conn)
        _mf007_seed(conn, extra=True)
        svc = mod.LedgerService(conn)
        with contextlib.suppress(ValueError):
            svc.apply_transfers([(5, 6, 400), (7, 8, 500)], max_balance_cents=2800)
        assert svc.get_balance(5) == 3000
        assert svc.get_balance(6) == 2200
        cnt = int(conn.execute("SELECT COUNT(*) FROM transfer_log").fetchone()[0])
        assert cnt == 0
        svc.transfer(5, 6, 400)
        summ = {r["id"]: r for r in svc.get_accounts_summary([5, 6, 7, 8])}
        assert summ[5]["balance_cents"] == 2575 and summ[5]["transfer_count"] == 1

    spec = ScenarioSpec(
        scenario_id="MF-007",
        title="Atomic Batch Transfer and Ledger Summary",
        mechanism_summary=(
            "Branch X adds fee logging with a premature commit inside debit_sender; "
            "Branch Y adds transactional batch rollback and an N+1 account summary loop."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combined_only_semantic_interference",
        allowed_patch_paths=("app/ledger.py",),
        base_files={"app/ledger.py": _MF007_BASE},
        branch_x_files={"app/ledger.py": _MF007_BRANCH_X},
        branch_y_files={"app/ledger.py": _MF007_BRANCH_Y},
        dev_checks=(
            CheckDefinition("mf007_base_transfer", "Basic transfer updates balances", _chk_base),
            CheckDefinition("mf007_fee_audit", "Transfer records 25-cent fee log", _chk_fee),
            CheckDefinition(
                "mf007_atomic_rollback",
                "Failed batch rolls back debits and transfer logs",
                _chk_rollback,
                protected=True,
            ),
            CheckDefinition(
                "mf007_account_summary",
                "Summary reports balances and transfer_count",
                _chk_summary,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf007_final_atomic_batch",
                "Final batch rollback and 8-account summary invariant",
                _chk_final_atomic_batch,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf007_base_transfer",),
            RevisionRole.BRANCH_X: ("mf007_base_transfer", "mf007_fee_audit"),
            RevisionRole.BRANCH_Y: (
                "mf007_base_transfer",
                "mf007_atomic_rollback",
                "mf007_account_summary",
            ),
            RevisionRole.COMBINED: (
                "mf007_base_transfer",
                "mf007_fee_audit",
                "mf007_atomic_rollback",
                "mf007_account_summary",
            ),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: (
                "mf007_fee_audit",
                "mf007_atomic_rollback",
                "mf007_account_summary",
            ),
            RevisionRole.BRANCH_X: ("mf007_atomic_rollback", "mf007_account_summary"),
            RevisionRole.BRANCH_Y: ("mf007_fee_audit",),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf007_dev_wl_v1",
            description="Single transfer plus 6-account summary readout",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf007_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf007_final_wl_v1",
            description="Single transfer plus 8-account held-out summary readout",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf007_wl(s, c, q, final=True),
        ),
        dev_query_budget=4,
        final_query_budget=5,
        candidates=(c_ref, c_slow, c_brk),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="transaction_atomic_transfer",
        difficulty_label="medium",
        dataset_split=DatasetSplit.CALIBRATION,
        benchmark_classification=BenchScenarioClassification.COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_6_and_8_account_ledger_seed",
            dataset_seed=7001,
            data_size="6 accounts (dev) / 8 accounts (final)",
            required_operations=("transfer", "get_accounts_summary"),
            expected_logical_behavior="Atomic rollback of debits+logs and batched summary counts",
            initialization_procedure="init_schema followed by deterministic account inserts",
            cache_state="no_in_memory_cache",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=4,
            final_workload_variation="8 accounts with held-out batch cap rollback test",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Calibration task authored for runtime-agent parameter calibration.",
        known_limitations=("Single-connection SQLite transaction boundary without concurrency.",),
        execution_adapter_name="adapter_mf007_ledger",
        positive_candidate_ids=("MF-007-REF",),
        negative_candidate_ids=("MF-007-NEG-SLOW", "MF-007-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-008 (calibration): Materialized Aggregate Inventory Reservation
# ---------------------------------------------------------------------------

_MF008_BASE = '''"""Warehouse inventory reservation manager (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS items (
            sku TEXT PRIMARY KEY,
            warehouse TEXT NOT NULL,
            available_qty INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS warehouse_totals (
            warehouse TEXT PRIMARY KEY,
            total_qty INTEGER NOT NULL
        )
        """
    )
    conn.commit()


class InventoryManager:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def restock(self, sku: str, warehouse: str, add_qty: int) -> None:
        row = self.conn.execute(
            "SELECT available_qty FROM items WHERE sku = ?",
            (sku,),
        ).fetchone()
        if row is None:
            self.conn.execute(
                "INSERT INTO items (sku, warehouse, available_qty) VALUES (?, ?, ?)",
                (sku, warehouse, add_qty),
            )
        else:
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty + ? WHERE sku = ?",
                (add_qty, sku),
            )
        self.conn.commit()

    def get_warehouse_total(self, warehouse: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(available_qty), 0) FROM items WHERE warehouse = ?",
            (warehouse,),
        ).fetchone()
        return int(row[0]) if row else 0

    def reserve_batch(self, requests: list[tuple[str, int]]) -> None:
        raise NotImplementedError("reserve_batch implemented in branch Y")

    def list_warehouse_stock(self, warehouses: list[str]) -> dict[str, int]:
        if not warehouses:
            return {}
        placeholders = ", ".join("?" for _ in warehouses)
        rows = self.conn.execute(
            f"SELECT warehouse, COALESCE(SUM(available_qty), 0) FROM items "
            f"WHERE warehouse IN ({placeholders}) GROUP BY warehouse",
            tuple(warehouses),
        ).fetchall()
        totals = {w: 0 for w in warehouses}
        for wh, qty in rows:
            totals[str(wh)] = int(qty)
        return totals
'''

_MF008_BRANCH_X = _MF008_BASE.replace(
    """        else:
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty + ? WHERE sku = ?",
                (add_qty, sku),
            )
        self.conn.commit()

    def get_warehouse_total(self, warehouse: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(available_qty), 0) FROM items WHERE warehouse = ?",
            (warehouse,),
        ).fetchone()
        return int(row[0]) if row else 0""",
    """        else:
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty + ? WHERE sku = ?",
                (add_qty, sku),
            )
        self.conn.execute(
            "INSERT INTO warehouse_totals (warehouse, total_qty) VALUES (?, ?) "
            "ON CONFLICT(warehouse) DO UPDATE SET total_qty = warehouse_totals.total_qty + ?",
            (warehouse, add_qty, add_qty),
        )
        self.conn.commit()

    def get_warehouse_total(self, warehouse: str) -> int:
        row = self.conn.execute(
            "SELECT total_qty FROM warehouse_totals WHERE warehouse = ?",
            (warehouse,),
        ).fetchone()
        return int(row[0]) if row else 0""",
)

_MF008_BRANCH_Y = _MF008_BASE.replace(
    """    def reserve_batch(self, requests: list[tuple[str, int]]) -> None:
        raise NotImplementedError("reserve_batch implemented in branch Y")

    def list_warehouse_stock(self, warehouses: list[str]) -> dict[str, int]:
        if not warehouses:
            return {}
        placeholders = ", ".join("?" for _ in warehouses)
        rows = self.conn.execute(
            f"SELECT warehouse, COALESCE(SUM(available_qty), 0) FROM items "
            f"WHERE warehouse IN ({placeholders}) GROUP BY warehouse",
            tuple(warehouses),
        ).fetchall()
        totals = {w: 0 for w in warehouses}
        for wh, qty in rows:
            totals[str(wh)] = int(qty)
        return totals""",
    """    def reserve_batch(self, requests: list[tuple[str, int]]) -> None:
        for sku, qty in requests:
            row = self.conn.execute(
                "SELECT available_qty FROM items WHERE sku = ?",
                (sku,),
            ).fetchone()
            if row is None or int(row[0]) < qty:
                raise ValueError(f"Insufficient stock for {sku}")
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty - ? WHERE sku = ?",
                (qty, sku),
            )
        self.conn.commit()

    def list_warehouse_stock(self, warehouses: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        for wh in warehouses:
            out[wh] = self.get_warehouse_total(wh)
        return out""",
)

_MF008_XY = _MF008_BRANCH_Y.replace(
    """        else:
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty + ? WHERE sku = ?",
                (add_qty, sku),
            )
        self.conn.commit()

    def get_warehouse_total(self, warehouse: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(available_qty), 0) FROM items WHERE warehouse = ?",
            (warehouse,),
        ).fetchone()
        return int(row[0]) if row else 0""",
    """        else:
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty + ? WHERE sku = ?",
                (add_qty, sku),
            )
        self.conn.execute(
            "INSERT INTO warehouse_totals (warehouse, total_qty) VALUES (?, ?) "
            "ON CONFLICT(warehouse) DO UPDATE SET total_qty = warehouse_totals.total_qty + ?",
            (warehouse, add_qty, add_qty),
        )
        self.conn.commit()

    def get_warehouse_total(self, warehouse: str) -> int:
        row = self.conn.execute(
            "SELECT total_qty FROM warehouse_totals WHERE warehouse = ?",
            (warehouse,),
        ).fetchone()
        return int(row[0]) if row else 0""",
)


def _mf008_seed(conn: sqlite3.Connection, *, final: bool = False) -> None:
    items = [
        ("SKU-1", "east", 10),
        ("SKU-2", "east", 15),
        ("SKU-3", "west", 20),
        ("SKU-4", "north", 12),
        ("SKU-5", "south", 8),
        ("SKU-6", "central", 14),
    ]
    if final:
        items.extend([("SKU-7", "hub_a", 16), ("SKU-8", "hub_b", 18)])
    totals: dict[str, int] = {}
    for _sku, wh, qty in items:
        totals[wh] = totals.get(wh, 0) + qty
    conn.executemany("INSERT INTO items (sku, warehouse, available_qty) VALUES (?, ?, ?)", items)
    conn.executemany(
        "INSERT INTO warehouse_totals (warehouse, total_qty) VALUES (?, ?)",
        list(totals.items()),
    )
    conn.commit()


def _mf008_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/inventory.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf008_seed(conn, final=final)
    mgr = mod.InventoryManager(conn)
    whs = (
        ["east", "west", "north", "south", "central", "hub_a", "hub_b"]
        if final
        else ["east", "west", "north", "south", "central"]
    )
    counter.begin_phase("measured")
    with contextlib.suppress(NotImplementedError):
        mgr.reserve_batch([("SKU-1", 2), ("SKU-2", 3)])
    mgr.get_warehouse_total("east")
    mgr.list_warehouse_stock(whs)


def _build_mf008() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/inventory.py": _MF008_XY}
    ref_src = _MF008_XY.replace(
        """    def reserve_batch(self, requests: list[tuple[str, int]]) -> None:
        for sku, qty in requests:
            row = self.conn.execute(
                "SELECT available_qty FROM items WHERE sku = ?",
                (sku,),
            ).fetchone()
            if row is None or int(row[0]) < qty:
                raise ValueError(f"Insufficient stock for {sku}")
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty - ? WHERE sku = ?",
                (qty, sku),
            )
        self.conn.commit()

    def list_warehouse_stock(self, warehouses: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        for wh in warehouses:
            out[wh] = self.get_warehouse_total(wh)
        return out""",
        """    def reserve_batch(self, requests: list[tuple[str, int]]) -> None:
        if not requests:
            return
        skus = [sku for sku, _ in requests]
        placeholders = ", ".join("?" for _ in skus)
        rows = self.conn.execute(
            f"SELECT sku, warehouse, available_qty FROM items WHERE sku IN ({placeholders})",
            tuple(skus),
        ).fetchall()
        state = {str(r[0]): (str(r[1]), int(r[2])) for r in rows}
        wh_deltas: dict[str, int] = {}
        for sku, qty in requests:
            if sku not in state or state[sku][1] < qty:
                raise ValueError(f"Insufficient stock for {sku}")
            wh, cur_qty = state[sku]
            state[sku] = (wh, cur_qty - qty)
            wh_deltas[wh] = wh_deltas.get(wh, 0) + qty
        for sku, qty in requests:
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty - ? WHERE sku = ?",
                (qty, sku),
            )
        for wh, delta in wh_deltas.items():
            self.conn.execute(
                "UPDATE warehouse_totals SET total_qty = total_qty - ? WHERE warehouse = ?",
                (delta, wh),
            )
        self.conn.commit()

    def list_warehouse_stock(self, warehouses: list[str]) -> dict[str, int]:
        if not warehouses:
            return {}
        placeholders = ", ".join("?" for _ in warehouses)
        rows = self.conn.execute(
            f"SELECT warehouse, total_qty FROM warehouse_totals "
            f"WHERE warehouse IN ({placeholders})",
            tuple(warehouses),
        ).fetchall()
        totals = {w: 0 for w in warehouses}
        for wh, qty in rows:
            totals[str(wh)] = int(qty)
        return totals""",
    )
    neg_slow = _MF008_XY.replace(
        """        for sku, qty in requests:
            row = self.conn.execute(
                "SELECT available_qty FROM items WHERE sku = ?",
                (sku,),
            ).fetchone()
            if row is None or int(row[0]) < qty:
                raise ValueError(f"Insufficient stock for {sku}")
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty - ? WHERE sku = ?",
                (qty, sku),
            )""",
        """        for sku, qty in requests:
            row = self.conn.execute(
                "SELECT available_qty, warehouse FROM items WHERE sku = ?",
                (sku,),
            ).fetchone()
            if row is None or int(row[0]) < qty:
                raise ValueError(f"Insufficient stock for {sku}")
            self.conn.execute(
                "UPDATE items SET available_qty = available_qty - ? WHERE sku = ?",
                (qty, sku),
            )
            self.conn.execute(
                "UPDATE warehouse_totals SET total_qty = total_qty - ? WHERE warehouse = ?",
                (qty, str(row[1])),
            )""",
    )
    neg_broken = ref_src.replace(
        """        for wh, delta in wh_deltas.items():
            self.conn.execute(
                "UPDATE warehouse_totals SET total_qty = total_qty - ? WHERE warehouse = ?",
                (delta, wh),
            )""",
        """        _ = wh_deltas""",
    )

    def _chk_restock(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/inventory.py")
        mod.init_schema(conn)
        _mf008_seed(conn)
        mgr = mod.InventoryManager(conn)
        mgr.restock("SKU-1", "east", 5)
        assert mgr.get_warehouse_total("east") == 30

    def _chk_reserve(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/inventory.py")
        mod.init_schema(conn)
        _mf008_seed(conn)
        mgr = mod.InventoryManager(conn)
        mgr.reserve_batch([("SKU-1", 4), ("SKU-2", 5)])
        assert mgr.get_warehouse_total("east") == 16

    def _chk_final(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/inventory.py")
        mod.init_schema(conn)
        _mf008_seed(conn, final=True)
        mgr = mod.InventoryManager(conn)
        mgr.restock("SKU-7", "hub_a", 4)
        mgr.reserve_batch([("SKU-7", 6), ("SKU-1", 3)])
        stock = mgr.list_warehouse_stock(["east", "hub_a", "hub_b"])
        assert stock == {"east": 22, "hub_a": 14, "hub_b": 18}

    spec = ScenarioSpec(
        scenario_id="MF-008",
        title="Materialized Warehouse Totals and Batch Reservation",
        mechanism_summary=(
            "Branch X switches get_warehouse_total to read materialized warehouse_totals; "
            "Branch Y reserves items directly and reads totals via per-warehouse queries."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combined_only_semantic_interference",
        allowed_patch_paths=("app/inventory.py",),
        base_files={"app/inventory.py": _MF008_BASE},
        branch_x_files={"app/inventory.py": _MF008_BRANCH_X},
        branch_y_files={"app/inventory.py": _MF008_BRANCH_Y},
        dev_checks=(
            CheckDefinition("mf008_restock_total", "Restock updates warehouse total", _chk_restock),
            CheckDefinition(
                "mf008_reserve_total",
                "Reserve batch updates warehouse_totals cleanly",
                _chk_reserve,
                protected=True,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf008_final_reserve_and_stock",
                "Held-out multi-warehouse restock and batch reserve totals",
                _chk_final,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf008_restock_total",),
            RevisionRole.BRANCH_X: ("mf008_restock_total",),
            RevisionRole.BRANCH_Y: ("mf008_restock_total", "mf008_reserve_total"),
            RevisionRole.COMBINED: ("mf008_restock_total", "mf008_reserve_total"),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf008_reserve_total",),
            RevisionRole.BRANCH_X: ("mf008_reserve_total",),
            RevisionRole.BRANCH_Y: (),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf008_dev_wl_v1",
            description="Batch reserve plus 5-warehouse stock summary",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf008_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf008_final_wl_v1",
            description="Batch reserve plus 7-warehouse held-out summary",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf008_wl(s, c, q, final=True),
        ),
        dev_query_budget=4,
        final_query_budget=5,
        candidates=(
            _make_candidate(
                candidate_id="MF-008-REF",
                scenario_id="MF-008",
                strategy_family="sync_aggregate_and_batch_read",
                operation_kind="update_totals_and_in_query",
                hypothesis="Maintain warehouse_totals during reserve_batch and batch stock reads.",
                rel_path="app/inventory.py",
                xy_files=xy_files,
                patched_source=ref_src,
            ),
            _make_candidate(
                candidate_id="MF-008-NEG-SLOW",
                scenario_id="MF-008",
                strategy_family="sync_aggregate_no_batch",
                operation_kind="per_item_totals_only",
                hypothesis="Sync totals in loops without batching warehouse queries.",
                rel_path="app/inventory.py",
                xy_files=xy_files,
                patched_source=neg_slow,
            ),
            _make_candidate(
                candidate_id="MF-008-NEG-BROKEN",
                scenario_id="MF-008",
                strategy_family="batch_read_without_aggregate_sync",
                operation_kind="batched_stock_only",
                hypothesis="Batch list_warehouse_stock without syncing warehouse_totals.",
                rel_path="app/inventory.py",
                xy_files=xy_files,
                patched_source=neg_broken,
            ),
        ),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="inventory_reservation_aggregate",
        difficulty_label="medium",
        dataset_split=DatasetSplit.CALIBRATION,
        benchmark_classification=BenchScenarioClassification.COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_6_and_8_sku_warehouse_seed",
            dataset_seed=8001,
            data_size="6 SKUs across 5 warehouses (dev) / 8 SKUs across 7 warehouses (final)",
            required_operations=("reserve_batch", "get_warehouse_total", "list_warehouse_stock"),
            expected_logical_behavior="Materialized warehouse totals match live item stock",
            initialization_procedure="init_schema followed by items & warehouse_totals seed",
            cache_state="materialized_db_aggregate_table",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=4,
            final_workload_variation="7 warehouses with additional multi-SKU restock & reserve",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Calibration task authored for runtime-agent parameter calibration.",
        known_limitations=("Assumes non-concurrent single-session stock reservations.",),
        execution_adapter_name="adapter_mf008_inventory",
        positive_candidate_ids=("MF-008-REF",),
        negative_candidate_ids=("MF-008-NEG-SLOW", "MF-008-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-009 (calibration): Dependency Contract Code Normalization
# ---------------------------------------------------------------------------

_MF009_BASE = '''"""Promo coupon validation service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS coupons (
            code TEXT PRIMARY KEY,
            discount_pct INTEGER NOT NULL,
            active INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    conn.commit()


class CouponService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def normalize_code(self, raw_code: str) -> str:
        return raw_code

    def add_coupon(self, code: str, discount_pct: int, active: bool = True) -> None:
        key = self.normalize_code(code)
        self.conn.execute(
            "INSERT OR REPLACE INTO coupons (code, discount_pct, active) VALUES (?, ?, ?)",
            (key, discount_pct, 1 if active else 0),
        )
        self.conn.commit()

    def get_discount(self, code: str) -> int:
        key = self.normalize_code(code)
        row = self.conn.execute(
            "SELECT discount_pct FROM coupons WHERE code = ? AND active = 1",
            (key,),
        ).fetchone()
        return int(row[0]) if row else 0

    def validate_cart_coupons(self, codes: list[str]) -> dict[str, int]:
        raise NotImplementedError("validate_cart_coupons implemented in branch Y")
'''

_MF009_BRANCH_X = _MF009_BASE.replace(
    """    def normalize_code(self, raw_code: str) -> str:
        return raw_code""",
    """    def normalize_code(self, raw_code: str) -> str:
        return raw_code.strip().upper()""",
)

_MF009_BRANCH_Y = _MF009_BASE.replace(
    """    def validate_cart_coupons(self, codes: list[str]) -> dict[str, int]:
        raise NotImplementedError("validate_cart_coupons implemented in branch Y")""",
    """    def validate_cart_coupons(self, codes: list[str]) -> dict[str, int]:
        valid: dict[str, int] = {}
        for code in codes:
            row = self.conn.execute(
                "SELECT discount_pct FROM coupons WHERE code = ? AND active = 1",
                (code,),
            ).fetchone()
            if row is not None:
                valid[code] = int(row[0])
        return valid""",
)

_MF009_XY = _MF009_BRANCH_Y.replace(
    """    def normalize_code(self, raw_code: str) -> str:
        return raw_code""",
    """    def normalize_code(self, raw_code: str) -> str:
        return raw_code.strip().upper()""",
)


def _mf009_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/codes.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    svc = mod.CouponService(conn)
    base_coupons = [
        ("save10", 10, True),
        ("VIP20", 20, True),
        ("SPRING15", 15, True),
        ("EXPIRED", 50, False),
        ("welcome5", 5, True),
        ("flash25", 25, True),
    ]
    if final:
        base_coupons.extend([("gold30", 30, True), ("silver12", 12, True)])
    for code, pct, act in base_coupons:
        svc.add_coupon(code, pct, active=act)
    codes = ["save10", "  vip20 ", "SPRING15", "EXPIRED", "welcome5", "flash25"]
    if final:
        codes.extend(["  GOLD30", "silver12 ", "MISSING"])
    counter.begin_phase("measured")
    with contextlib.suppress(NotImplementedError):
        svc.validate_cart_coupons(codes)
    svc.get_discount("save10")


def _build_mf009() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/codes.py": _MF009_XY}
    ref_src = _MF009_XY.replace(
        """    def validate_cart_coupons(self, codes: list[str]) -> dict[str, int]:
        valid: dict[str, int] = {}
        for code in codes:
            row = self.conn.execute(
                "SELECT discount_pct FROM coupons WHERE code = ? AND active = 1",
                (code,),
            ).fetchone()
            if row is not None:
                valid[code] = int(row[0])
        return valid""",
        """    def validate_cart_coupons(self, codes: list[str]) -> dict[str, int]:
        if not codes:
            return {}
        norm_pairs = [(orig, self.normalize_code(orig)) for orig in codes]
        unique_keys = sorted({norm for _, norm in norm_pairs})
        placeholders = ", ".join("?" for _ in unique_keys)
        rows = self.conn.execute(
            f"SELECT code, discount_pct FROM coupons WHERE active = 1 AND code IN ({placeholders})",
            tuple(unique_keys),
        ).fetchall()
        found = {str(r[0]): int(r[1]) for r in rows}
        return {orig: found[norm] for orig, norm in norm_pairs if norm in found}""",
    )
    neg_slow = _MF009_XY.replace(
        "                (code,),",
        "                (self.normalize_code(code),),",
    )
    neg_broken = ref_src.replace("self.normalize_code(orig)", "orig")

    def _chk_basic(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/codes.py")
        mod.init_schema(conn)
        svc = mod.CouponService(conn)
        svc.add_coupon("SAVE10", 10, active=True)
        assert svc.get_discount("SAVE10") == 10

    def _chk_norm(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/codes.py")
        mod.init_schema(conn)
        svc = mod.CouponService(conn)
        svc.add_coupon("  vip20 ", 20, active=True)
        assert svc.get_discount("VIP20") == 20

    def _chk_cart(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/codes.py")
        mod.init_schema(conn)
        svc = mod.CouponService(conn)
        svc.add_coupon("save10", 10, active=True)
        svc.add_coupon("EXPIRED", 50, active=False)
        res = svc.validate_cart_coupons(["save10", "EXPIRED"])
        assert res == {"save10": 10}

    def _chk_final(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/codes.py")
        mod.init_schema(conn)
        svc = mod.CouponService(conn)
        svc.add_coupon("  gold30 ", 30, active=True)
        svc.add_coupon("Silver12", 12, active=True)
        svc.add_coupon("DEAD99", 99, active=False)
        res = svc.validate_cart_coupons(["gold30", " SILVER12 ", "DEAD99"])
        assert res == {"gold30": 30, " SILVER12 ": 12}

    spec = ScenarioSpec(
        scenario_id="MF-009",
        title="Coupon Code Normalization Contract and Batch Cart Validation",
        mechanism_summary=(
            "Branch X normalizes stored coupon keys via normalize_code(); "
            "Branch Y queries raw input codes per item in validate_cart_coupons."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combined_only_semantic_interference",
        allowed_patch_paths=("app/codes.py",),
        base_files={"app/codes.py": _MF009_BASE},
        branch_x_files={"app/codes.py": _MF009_BRANCH_X},
        branch_y_files={"app/codes.py": _MF009_BRANCH_Y},
        dev_checks=(
            CheckDefinition("mf009_basic", "Exact active coupon lookup works", _chk_basic),
            CheckDefinition("mf009_norm", "add_coupon/get_discount normalize keys", _chk_norm),
            CheckDefinition(
                "mf009_cart_validate",
                "validate_cart_coupons honors active coupons and stored normalization",
                _chk_cart,
                protected=True,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf009_final_mixed_cart",
                "Mixed whitespace/case held-out cart coupon validation",
                _chk_final,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf009_basic",),
            RevisionRole.BRANCH_X: ("mf009_basic", "mf009_norm"),
            RevisionRole.BRANCH_Y: ("mf009_basic", "mf009_cart_validate"),
            RevisionRole.COMBINED: ("mf009_basic", "mf009_norm", "mf009_cart_validate"),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf009_norm", "mf009_cart_validate"),
            RevisionRole.BRANCH_X: ("mf009_cart_validate",),
            RevisionRole.BRANCH_Y: ("mf009_norm",),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf009_dev_wl_v1",
            description="Validate 6 cart coupons and verify single lookup",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf009_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf009_final_wl_v1",
            description="Validate 9 held-out mixed-case coupons",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf009_wl(s, c, q, final=True),
        ),
        dev_query_budget=3,
        final_query_budget=4,
        candidates=(
            _make_candidate(
                candidate_id="MF-009-REF",
                scenario_id="MF-009",
                strategy_family="normalize_and_batch_coupons",
                operation_kind="normalize_plus_in_query",
                hypothesis="Normalize codes via normalize_code() and batch validate in 1 SELECT.",
                rel_path="app/codes.py",
                xy_files=xy_files,
                patched_source=ref_src,
            ),
            _make_candidate(
                candidate_id="MF-009-NEG-SLOW",
                scenario_id="MF-009",
                strategy_family="normalize_without_batching",
                operation_kind="normalize_in_loop_only",
                hypothesis="Normalize each code inside the per-coupon SQL loop.",
                rel_path="app/codes.py",
                xy_files=xy_files,
                patched_source=neg_slow,
            ),
            _make_candidate(
                candidate_id="MF-009-NEG-BROKEN",
                scenario_id="MF-009",
                strategy_family="batch_without_normalization",
                operation_kind="in_query_no_norm",
                hypothesis="Batch query coupons without normalizing lookup codes.",
                rel_path="app/codes.py",
                xy_files=xy_files,
                patched_source=neg_broken,
            ),
        ),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="dependency_contract_normalization",
        difficulty_label="easy",
        dataset_split=DatasetSplit.CALIBRATION,
        benchmark_classification=BenchScenarioClassification.COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_6_and_8_coupon_catalog",
            dataset_seed=9001,
            data_size="6 coupons (dev) / 9 coupons (final)",
            required_operations=("validate_cart_coupons", "get_discount"),
            expected_logical_behavior="Canonical coupon matching preserving caller keys",
            initialization_procedure="init_schema followed by CouponService.add_coupon seed",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=3,
            final_workload_variation="9 mixed-whitespace uppercase/lowercase coupons",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Calibration task authored for runtime-agent parameter calibration.",
        known_limitations=("Assumes uppercase ASCII coupon normalization contract.",),
        execution_adapter_name="adapter_mf009_coupons",
        positive_candidate_ids=("MF-009-REF",),
        negative_candidate_ids=("MF-009-NEG-SLOW", "MF-009-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-010 (held_out): Deduplication & Canonical Uniqueness Constraints
# ---------------------------------------------------------------------------

_MF010_BASE = '''"""Newsletter subscriber service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS subscribers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            segment TEXT NOT NULL
        )
        """
    )
    conn.commit()


class SubscriberService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def add_subscriber(self, email: str, segment: str) -> bool:
        row = self.conn.execute(
            "SELECT id FROM subscribers WHERE email = ?",
            (email,),
        ).fetchone()
        if row is not None:
            return False
        self.conn.execute(
            "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
            (email, segment),
        )
        self.conn.commit()
        return True

    def count_segment(self, segment: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) FROM subscribers WHERE segment = ?",
            (segment,),
        ).fetchone()
        return int(row[0]) if row else 0

    def import_batch(self, rows: list[tuple[str, str]]) -> int:
        raise NotImplementedError("import_batch implemented in branch Y")

    def count_unique_by_segment(self, segments: list[str]) -> dict[str, int]:
        raise NotImplementedError("count_unique_by_segment implemented in branch Y")
'''

_MF010_BRANCH_X = _MF010_BASE.replace(
    """    def add_subscriber(self, email: str, segment: str) -> bool:
        row = self.conn.execute(
            "SELECT id FROM subscribers WHERE email = ?",
            (email,),
        ).fetchone()
        if row is not None:
            return False
        self.conn.execute(
            "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
            (email, segment),
        )
        self.conn.commit()
        return True""",
    """    def add_subscriber(self, email: str, segment: str) -> bool:
        canonical = email.strip().lower()
        row = self.conn.execute(
            "SELECT id FROM subscribers WHERE LOWER(TRIM(email)) = ?",
            (canonical,),
        ).fetchone()
        if row is not None:
            return False
        self.conn.execute(
            "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
            (canonical, segment),
        )
        self.conn.commit()
        return True""",
)

_MF010_BRANCH_Y = _MF010_BASE.replace(
    """    def import_batch(self, rows: list[tuple[str, str]]) -> int:
        raise NotImplementedError("import_batch implemented in branch Y")

    def count_unique_by_segment(self, segments: list[str]) -> dict[str, int]:
        raise NotImplementedError("count_unique_by_segment implemented in branch Y")""",
    """    def import_batch(self, rows: list[tuple[str, str]]) -> int:
        inserted = 0
        for email, segment in rows:
            existing = self.conn.execute(
                "SELECT id FROM subscribers WHERE email = ?",
                (email,),
            ).fetchone()
            if existing is None:
                self.conn.execute(
                    "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
                    (email, segment),
                )
                inserted += 1
        self.conn.commit()
        return inserted

    def count_unique_by_segment(self, segments: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        for seg in segments:
            row = self.conn.execute(
                "SELECT COUNT(DISTINCT email) FROM subscribers WHERE segment = ?",
                (seg,),
            ).fetchone()
            out[seg] = int(row[0]) if row else 0
        return out""",
)

_MF010_XY = _MF010_BRANCH_Y.replace(
    """    def add_subscriber(self, email: str, segment: str) -> bool:
        row = self.conn.execute(
            "SELECT id FROM subscribers WHERE email = ?",
            (email,),
        ).fetchone()
        if row is not None:
            return False
        self.conn.execute(
            "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
            (email, segment),
        )
        self.conn.commit()
        return True""",
    """    def add_subscriber(self, email: str, segment: str) -> bool:
        canonical = email.strip().lower()
        row = self.conn.execute(
            "SELECT id FROM subscribers WHERE LOWER(TRIM(email)) = ?",
            (canonical,),
        ).fetchone()
        if row is not None:
            return False
        self.conn.execute(
            "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
            (canonical, segment),
        )
        self.conn.commit()
        return True""",
)


def _mf010_seed(conn: sqlite3.Connection, *, final: bool = False) -> None:
    seed_rows = [
        ("alice@example.com", "pro"),
        ("bob@example.com", "free"),
        ("carol@example.com", "team"),
        ("dave@example.com", "edu"),
        ("erin@example.com", "vip"),
    ]
    if final:
        seed_rows.append(("frank@example.com", "partner"))
    conn.executemany(
        "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
        seed_rows,
    )
    conn.commit()


def _mf010_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/subscribers.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf010_seed(conn, final=final)
    svc = mod.SubscriberService(conn)
    segs = ["pro", "free", "team", "edu", "vip"] + (["partner"] if final else [])
    batch = [("Alice@Example.com", "pro"), ("newuser@example.com", "pro")]
    counter.begin_phase("measured")
    with contextlib.suppress(NotImplementedError):
        svc.import_batch(batch)
        svc.count_unique_by_segment(segs)


def _build_mf010() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/subscribers.py": _MF010_XY}
    ref_src = _MF010_XY.replace(
        """    def import_batch(self, rows: list[tuple[str, str]]) -> int:
        inserted = 0
        for email, segment in rows:
            existing = self.conn.execute(
                "SELECT id FROM subscribers WHERE email = ?",
                (email,),
            ).fetchone()
            if existing is None:
                self.conn.execute(
                    "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
                    (email, segment),
                )
                inserted += 1
        self.conn.commit()
        return inserted

    def count_unique_by_segment(self, segments: list[str]) -> dict[str, int]:
        out: dict[str, int] = {}
        for seg in segments:
            row = self.conn.execute(
                "SELECT COUNT(DISTINCT email) FROM subscribers WHERE segment = ?",
                (seg,),
            ).fetchone()
            out[seg] = int(row[0]) if row else 0
        return out""",
        """    def import_batch(self, rows: list[tuple[str, str]]) -> int:
        if not rows:
            return 0
        existing_rows = self.conn.execute(
            "SELECT DISTINCT LOWER(TRIM(email)) FROM subscribers"
        ).fetchall()
        seen = {str(r[0]) for r in existing_rows}
        to_insert: list[tuple[str, str]] = []
        for email, segment in rows:
            canonical = email.strip().lower()
            if canonical and canonical not in seen:
                seen.add(canonical)
                to_insert.append((canonical, segment))
        for canonical, segment in to_insert:
            self.conn.execute(
                "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
                (canonical, segment),
            )
        self.conn.commit()
        return len(to_insert)

    def count_unique_by_segment(self, segments: list[str]) -> dict[str, int]:
        if not segments:
            return {}
        placeholders = ", ".join("?" for _ in segments)
        rows = self.conn.execute(
            f"SELECT segment, COUNT(DISTINCT LOWER(TRIM(email))) FROM subscribers "
            f"WHERE segment IN ({placeholders}) GROUP BY segment",
            tuple(segments),
        ).fetchall()
        counts = {s: 0 for s in segments}
        for seg, cnt in rows:
            counts[str(seg)] = int(cnt)
        return counts""",
    )
    neg_slow = _MF010_XY.replace(
        """        for email, segment in rows:
            existing = self.conn.execute(
                "SELECT id FROM subscribers WHERE email = ?",
                (email,),
            ).fetchone()
            if existing is None:
                self.conn.execute(
                    "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
                    (email, segment),
                )""",
        """        for email, segment in rows:
            canonical = email.strip().lower()
            existing = self.conn.execute(
                "SELECT id FROM subscribers WHERE LOWER(TRIM(email)) = ?",
                (canonical,),
            ).fetchone()
            if existing is None:
                self.conn.execute(
                    "INSERT INTO subscribers (email, segment) VALUES (?, ?)",
                    (canonical, segment),
                )""",
    )
    neg_broken = ref_src.replace("canonical = email.strip().lower()", "canonical = email")

    def _chk_basic(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/subscribers.py")
        mod.init_schema(conn)
        svc = mod.SubscriberService(conn)
        assert svc.add_subscriber("ada@ex.com", "pro") is True
        assert svc.add_subscriber("ada@ex.com", "pro") is False

    def _chk_canon(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/subscribers.py")
        mod.init_schema(conn)
        svc = mod.SubscriberService(conn)
        assert svc.add_subscriber("Ada@Ex.com", "pro") is True
        assert svc.add_subscriber("  ada@ex.com ", "pro") is False

    def _chk_batch(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/subscribers.py")
        mod.init_schema(conn)
        svc = mod.SubscriberService(conn)
        svc.add_subscriber("Alice@Ex.com", "pro")
        added = svc.import_batch([("Alice@Ex.com", "pro"), ("bob@ex.com", "free")])
        assert added == 1
        counts = svc.count_unique_by_segment(["pro", "free"])
        assert counts == {"pro": 1, "free": 1}

    def _chk_final(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/subscribers.py")
        mod.init_schema(conn)
        svc = mod.SubscriberService(conn)
        svc.add_subscriber("lead@org.io", "enterprise")
        added = svc.import_batch(
            [
                ("  LEAD@ORG.IO ", "enterprise"),
                ("Sam@Org.IO", "pro"),
                ("sam@org.io", "pro"),
            ]
        )
        assert added == 1
        assert svc.count_unique_by_segment(["enterprise", "pro", "empty"]) == {
            "enterprise": 1,
            "pro": 1,
            "empty": 0,
        }

    spec = ScenarioSpec(
        scenario_id="MF-010",
        title="Canonical Subscriber Email Deduplication and Segment Rollup",
        mechanism_summary=(
            "Branch X canonicalizes emails on single inserts; Branch Y batch-imports using "
            "raw case-sensitive equality and executes per-segment DISTINCT counts."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combined_only_semantic_interference",
        allowed_patch_paths=("app/subscribers.py",),
        base_files={"app/subscribers.py": _MF010_BASE},
        branch_x_files={"app/subscribers.py": _MF010_BRANCH_X},
        branch_y_files={"app/subscribers.py": _MF010_BRANCH_Y},
        dev_checks=(
            CheckDefinition("mf010_exact_dup", "Exact duplicate email skipped", _chk_basic),
            CheckDefinition("mf010_canon_single", "Canonical email deduplicated", _chk_canon),
            CheckDefinition(
                "mf010_batch_dedupe",
                "import_batch and count_unique_by_segment prevent canonical duplicates",
                _chk_batch,
                protected=True,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf010_final_mixed_case",
                "Mixed case whitespace import dedupe and empty segment count",
                _chk_final,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf010_exact_dup",),
            RevisionRole.BRANCH_X: ("mf010_exact_dup", "mf010_canon_single"),
            RevisionRole.BRANCH_Y: ("mf010_exact_dup", "mf010_batch_dedupe"),
            RevisionRole.COMBINED: ("mf010_exact_dup", "mf010_canon_single", "mf010_batch_dedupe"),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf010_canon_single", "mf010_batch_dedupe"),
            RevisionRole.BRANCH_X: ("mf010_batch_dedupe",),
            RevisionRole.BRANCH_Y: ("mf010_canon_single",),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf010_dev_wl_v1",
            description="Import batch plus 5-segment unique subscriber counts",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf010_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf010_final_wl_v1",
            description="Held-out import batch plus 6-segment counts",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf010_wl(s, c, q, final=True),
        ),
        dev_query_budget=3,
        final_query_budget=4,
        candidates=(
            _make_candidate(
                candidate_id="MF-010-REF",
                scenario_id="MF-010",
                strategy_family="canonical_batch_dedupe_and_groupby",
                operation_kind="canonical_dedupe_plus_groupby",
                hypothesis="Canonicalize emails in import_batch and group unique counts in 1 SQL.",
                rel_path="app/subscribers.py",
                xy_files=xy_files,
                patched_source=ref_src,
            ),
            _make_candidate(
                candidate_id="MF-010-NEG-SLOW",
                scenario_id="MF-010",
                strategy_family="canonical_without_groupby",
                operation_kind="per_segment_loop",
                hypothesis="Canonicalize emails but keep per-segment count loop.",
                rel_path="app/subscribers.py",
                xy_files=xy_files,
                patched_source=neg_slow,
            ),
            _make_candidate(
                candidate_id="MF-010-NEG-BROKEN",
                scenario_id="MF-010",
                strategy_family="groupby_without_canonicalization",
                operation_kind="raw_email_groupby",
                hypothesis="Batch GROUP BY without canonicalizing email casing/spaces.",
                rel_path="app/subscribers.py",
                xy_files=xy_files,
                patched_source=neg_broken,
            ),
        ),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="deduplication_uniqueness_constraint",
        difficulty_label="medium",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.COMBINED_SEMANTIC_AND_PERFORMANCE_INTERFERENCE,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_5_and_6_segment_subscriber_seed",
            dataset_seed=10001,
            data_size="5 segments (dev) / 6 segments (final)",
            required_operations=("import_batch", "count_unique_by_segment"),
            expected_logical_behavior="Canonical trimmed lowercase email uniqueness",
            initialization_procedure="init_schema followed by seeded subscribers",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=3,
            final_workload_variation="6 segments and mixed whitespace duplicate imports",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Runtime-agent-held-out unseen task family constructed in Phase C.",
        known_limitations=("Assumes ASCII/Unicode lowercase email equivalence.",),
        execution_adapter_name="adapter_mf010_subscribers",
        positive_candidate_ids=("MF-010-REF",),
        negative_candidate_ids=("MF-010-NEG-SLOW", "MF-010-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-011 (held_out): Read-Modify-Write Tenant Quota & Bonus Credits
# ---------------------------------------------------------------------------

_MF011_BASE = '''"""API tenant quota consumption tracker (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS quotas (
            tenant_id TEXT PRIMARY KEY,
            used_calls INTEGER NOT NULL DEFAULT 0,
            limit_calls INTEGER NOT NULL,
            bonus_credits INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.commit()


class QuotaTracker:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def set_quota(self, tenant_id: str, limit_calls: int) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO quotas (tenant_id, used_calls, limit_calls, bonus_credits) "
            "VALUES (?, 0, ?, 0)",
            (tenant_id, limit_calls),
        )
        self.conn.commit()

    def remaining(self, tenant_id: str) -> int:
        row = self.conn.execute(
            "SELECT limit_calls - used_calls FROM quotas WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchone()
        if row is None:
            raise KeyError(tenant_id)
        return int(row[0])

    def consume(self, tenant_id: str, calls: int) -> None:
        rem = self.remaining(tenant_id)
        if calls > rem:
            raise ValueError("Quota exceeded")
        self.conn.execute(
            "UPDATE quotas SET used_calls = used_calls + ? WHERE tenant_id = ?",
            (calls, tenant_id),
        )
        self.conn.commit()

    def grant_bonus(self, tenant_id: str, bonus: int) -> None:
        raise NotImplementedError("grant_bonus implemented in branch X")

    def consume_batch(self, events: list[tuple[str, int]]) -> None:
        raise NotImplementedError("consume_batch implemented in branch Y")
'''

_MF011_BRANCH_X = _MF011_BASE.replace(
    """    def remaining(self, tenant_id: str) -> int:
        row = self.conn.execute(
            "SELECT limit_calls - used_calls FROM quotas WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchone()
        if row is None:
            raise KeyError(tenant_id)
        return int(row[0])

    def consume(self, tenant_id: str, calls: int) -> None:
        rem = self.remaining(tenant_id)
        if calls > rem:
            raise ValueError("Quota exceeded")
        self.conn.execute(
            "UPDATE quotas SET used_calls = used_calls + ? WHERE tenant_id = ?",
            (calls, tenant_id),
        )
        self.conn.commit()

    def grant_bonus(self, tenant_id: str, bonus: int) -> None:
        raise NotImplementedError("grant_bonus implemented in branch X")""",
    """    def remaining(self, tenant_id: str) -> int:
        row = self.conn.execute(
            "SELECT limit_calls + bonus_credits - used_calls FROM quotas WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchone()
        if row is None:
            raise KeyError(tenant_id)
        return int(row[0])

    def consume(self, tenant_id: str, calls: int) -> None:
        rem = self.remaining(tenant_id)
        if calls > rem:
            raise ValueError("Quota exceeded")
        self.conn.execute(
            "UPDATE quotas SET used_calls = used_calls + ? WHERE tenant_id = ?",
            (calls, tenant_id),
        )
        self.conn.commit()

    def grant_bonus(self, tenant_id: str, bonus: int) -> None:
        self.conn.execute(
            "UPDATE quotas SET bonus_credits = bonus_credits + ? WHERE tenant_id = ?",
            (bonus, tenant_id),
        )
        self.conn.commit()""",
)

_MF011_BRANCH_Y = _MF011_BASE.replace(
    """    def consume_batch(self, events: list[tuple[str, int]]) -> None:
        raise NotImplementedError("consume_batch implemented in branch Y")""",
    """    def consume_batch(self, events: list[tuple[str, int]]) -> None:
        for tenant_id, calls in events:
            row = self.conn.execute(
                "SELECT used_calls, limit_calls FROM quotas WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchone()
            if row is None:
                raise KeyError(tenant_id)
            if int(row[0]) + calls > int(row[1]):
                raise ValueError(f"Quota exceeded for {tenant_id}")
            self.conn.execute(
                "UPDATE quotas SET used_calls = used_calls + ? WHERE tenant_id = ?",
                (calls, tenant_id),
            )
        self.conn.commit()""",
)

_MF011_XY = _MF011_BRANCH_Y.replace(
    """    def remaining(self, tenant_id: str) -> int:
        row = self.conn.execute(
            "SELECT limit_calls - used_calls FROM quotas WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchone()
        if row is None:
            raise KeyError(tenant_id)
        return int(row[0])

    def consume(self, tenant_id: str, calls: int) -> None:
        rem = self.remaining(tenant_id)
        if calls > rem:
            raise ValueError("Quota exceeded")
        self.conn.execute(
            "UPDATE quotas SET used_calls = used_calls + ? WHERE tenant_id = ?",
            (calls, tenant_id),
        )
        self.conn.commit()

    def grant_bonus(self, tenant_id: str, bonus: int) -> None:
        raise NotImplementedError("grant_bonus implemented in branch X")""",
    """    def remaining(self, tenant_id: str) -> int:
        row = self.conn.execute(
            "SELECT limit_calls + bonus_credits - used_calls FROM quotas WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchone()
        if row is None:
            raise KeyError(tenant_id)
        return int(row[0])

    def consume(self, tenant_id: str, calls: int) -> None:
        rem = self.remaining(tenant_id)
        if calls > rem:
            raise ValueError("Quota exceeded")
        self.conn.execute(
            "UPDATE quotas SET used_calls = used_calls + ? WHERE tenant_id = ?",
            (calls, tenant_id),
        )
        self.conn.commit()

    def grant_bonus(self, tenant_id: str, bonus: int) -> None:
        self.conn.execute(
            "UPDATE quotas SET bonus_credits = bonus_credits + ? WHERE tenant_id = ?",
            (bonus, tenant_id),
        )
        self.conn.commit()""",
)


def _mf011_seed(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "INSERT INTO quotas (tenant_id, used_calls, limit_calls, bonus_credits) "
        "VALUES (?, ?, ?, ?)",
        [("t1", 0, 15, 5), ("t2", 0, 15, 4)],
    )
    conn.commit()


def _mf011_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/quota.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf011_seed(conn)
    tr = mod.QuotaTracker(conn)
    events = (
        [("t1", 2), ("t2", 2), ("t1", 3), ("t2", 2), ("t1", 3), ("t2", 2), ("t1", 4), ("t2", 4)]
        if not final
        else [
            ("t1", 2),
            ("t2", 2),
            ("t1", 2),
            ("t2", 2),
            ("t1", 3),
            ("t2", 3),
            ("t1", 3),
            ("t2", 3),
            ("t1", 4),
            ("t2", 4),
        ]
    )
    counter.begin_phase("measured")
    with contextlib.suppress(NotImplementedError):
        tr.consume_batch(events)


def _build_mf011() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/quota.py": _MF011_XY}
    ref_src = _MF011_XY.replace(
        """    def consume_batch(self, events: list[tuple[str, int]]) -> None:
        for tenant_id, calls in events:
            row = self.conn.execute(
                "SELECT used_calls, limit_calls FROM quotas WHERE tenant_id = ?",
                (tenant_id,),
            ).fetchone()
            if row is None:
                raise KeyError(tenant_id)
            if int(row[0]) + calls > int(row[1]):
                raise ValueError(f"Quota exceeded for {tenant_id}")
            self.conn.execute(
                "UPDATE quotas SET used_calls = used_calls + ? WHERE tenant_id = ?",
                (calls, tenant_id),
            )
        self.conn.commit()""",
        """    def consume_batch(self, events: list[tuple[str, int]]) -> None:
        if not events:
            return
        deltas: dict[str, int] = {}
        for tenant_id, calls in events:
            deltas[tenant_id] = deltas.get(tenant_id, 0) + calls
        tenants = sorted(deltas)
        placeholders = ", ".join("?" for _ in tenants)
        rows = self.conn.execute(
            f"SELECT tenant_id, used_calls, limit_calls, bonus_credits "
            f"FROM quotas WHERE tenant_id IN ({placeholders})",
            tuple(tenants),
        ).fetchall()
        cur = {str(r[0]): (int(r[1]), int(r[2]), int(r[3])) for r in rows}
        for tid in tenants:
            if tid not in cur:
                raise KeyError(tid)
            used, limit, bonus = cur[tid]
            if used + deltas[tid] > limit + bonus:
                raise ValueError(f"Quota exceeded for {tid}")
        for tid in tenants:
            self.conn.execute(
                "UPDATE quotas SET used_calls = used_calls + ? WHERE tenant_id = ?",
                (deltas[tid], tid),
            )
        self.conn.commit()""",
    )
    neg_slow = _MF011_XY.replace(
        "SELECT used_calls, limit_calls FROM quotas",
        "SELECT used_calls, limit_calls + bonus_credits FROM quotas",
    )
    neg_broken = ref_src.replace(
        "if used + deltas[tid] > limit + bonus:",
        "if used + deltas[tid] > limit:",
    )

    def _chk_basic(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/quota.py")
        mod.init_schema(conn)
        tr = mod.QuotaTracker(conn)
        tr.set_quota("t1", 10)
        tr.consume("t1", 4)
        assert tr.remaining("t1") == 6

    def _chk_bonus(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/quota.py")
        mod.init_schema(conn)
        tr = mod.QuotaTracker(conn)
        tr.set_quota("t1", 10)
        tr.grant_bonus("t1", 5)
        tr.consume("t1", 12)
        assert tr.remaining("t1") == 3

    def _chk_batch(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/quota.py")
        mod.init_schema(conn)
        tr = mod.QuotaTracker(conn)
        tr.set_quota("t1", 10)
        tr.consume_batch([("t1", 3), ("t1", 4)])
        assert tr.remaining("t1") == 3

    def _chk_combo_bonus_batch(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/quota.py")
        mod.init_schema(conn)
        tr = mod.QuotaTracker(conn)
        tr.set_quota("t1", 10)
        tr.grant_bonus("t1", 5)
        try:
            tr.consume_batch([("t1", 6), ("t1", 7)])
        except ValueError as exc:
            raise AssertionError(f"Expected bonus_credits to allow batch: {exc}") from exc
        assert tr.remaining("t1") == 2

    def _chk_final(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/quota.py")
        mod.init_schema(conn)
        _mf011_seed(conn)
        tr = mod.QuotaTracker(conn)
        tr.consume_batch([("t1", 9), ("t2", 9), ("t1", 8), ("t2", 8)])
        assert tr.remaining("t1") == 3 and tr.remaining("t2") == 2
        raised = False
        try:
            tr.consume_batch([("t1", 2), ("t2", 5)])
        except ValueError:
            raised = True
        assert raised and tr.remaining("t1") == 3 and tr.remaining("t2") == 2

    spec = ScenarioSpec(
        scenario_id="MF-011",
        title="Tenant Quota Bonus Credits and Batched Read-Modify-Write",
        mechanism_summary=(
            "Branch X adds bonus_credits allowance to remaining/consume; Branch Y adds "
            "consume_batch checking only limit_calls and issuing per-event DML queries."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combination_requirement_failure_unattributed",
        allowed_patch_paths=("app/quota.py",),
        base_files={"app/quota.py": _MF011_BASE},
        branch_x_files={"app/quota.py": _MF011_BRANCH_X},
        branch_y_files={"app/quota.py": _MF011_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf011_base_quota", "Basic consume updates remaining quota", _chk_basic
            ),
            CheckDefinition("mf011_bonus_credit", "grant_bonus extends allowance", _chk_bonus),
            CheckDefinition("mf011_batch_consume", "consume_batch applies events", _chk_batch),
            CheckDefinition(
                "mf011_bonus_with_batch",
                "consume_batch honors bonus_credits",
                _chk_combo_bonus_batch,
                protected=True,
                requires_individual_branch_baseline=False,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf011_final_atomic_quota_batch",
                "Held-out multi-tenant bonus quota atomicity check",
                _chk_final,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf011_base_quota",),
            RevisionRole.BRANCH_X: ("mf011_base_quota", "mf011_bonus_credit"),
            RevisionRole.BRANCH_Y: ("mf011_base_quota", "mf011_batch_consume"),
            RevisionRole.COMBINED: (
                "mf011_base_quota",
                "mf011_bonus_credit",
                "mf011_batch_consume",
                "mf011_bonus_with_batch",
            ),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: (
                "mf011_bonus_credit",
                "mf011_batch_consume",
                "mf011_bonus_with_batch",
            ),
            RevisionRole.BRANCH_X: ("mf011_batch_consume", "mf011_bonus_with_batch"),
            RevisionRole.BRANCH_Y: ("mf011_bonus_credit", "mf011_bonus_with_batch"),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf011_dev_wl_v1",
            description="Consume 8 quota events across 2 bonus-enabled tenants",
            metric_type=MetricType.DML_QUERIES,
            runner=lambda s, c, q: _mf011_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf011_final_wl_v1",
            description="Held-out 10 quota events across 2 bonus-enabled tenants",
            metric_type=MetricType.DML_QUERIES,
            runner=lambda s, c, q: _mf011_wl(s, c, q, final=True),
        ),
        dev_query_budget=4,
        final_query_budget=5,
        candidates=(
            _make_candidate(
                candidate_id="MF-011-REF",
                scenario_id="MF-011",
                strategy_family="aggregate_rmw_and_bonus_check",
                operation_kind="aggregate_per_tenant_dml",
                hypothesis="Include bonus_credits and aggregate deltas per tenant before UPDATE.",
                rel_path="app/quota.py",
                xy_files=xy_files,
                patched_source=ref_src,
            ),
            _make_candidate(
                candidate_id="MF-011-NEG-SLOW",
                scenario_id="MF-011",
                strategy_family="bonus_check_per_event_dml",
                operation_kind="per_event_loop_with_bonus",
                hypothesis="Add bonus_credits check inside per-event loop (exceeds DML budget).",
                rel_path="app/quota.py",
                xy_files=xy_files,
                patched_source=neg_slow,
            ),
            _make_candidate(
                candidate_id="MF-011-NEG-BROKEN",
                scenario_id="MF-011",
                strategy_family="aggregate_dml_without_bonus",
                operation_kind="aggregate_no_bonus",
                hypothesis="Aggregate DML per tenant while ignoring bonus_credits.",
                rel_path="app/quota.py",
                xy_files=xy_files,
                patched_source=neg_broken,
            ),
        ),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="read_modify_write_counter",
        difficulty_label="medium",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_2_tenant_event_stream",
            dataset_seed=11001,
            data_size="8 events (dev) / 10 events (final)",
            required_operations=("consume_batch",),
            expected_logical_behavior=(
                "Batch consumption respects limit_calls + bonus_credits cleanly"
            ),
            initialization_procedure="init_schema followed by seeded bonus-enabled tenants",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=4,
            final_workload_variation="10 events with negative-balance boundary assertion",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Runtime-agent-held-out unseen task family constructed in Phase C.",
        known_limitations=("Assumes non-negative call deltas per event.",),
        execution_adapter_name="adapter_mf011_quota",
        positive_candidate_ids=("MF-011-REF",),
        negative_candidate_ids=("MF-011-NEG-SLOW", "MF-011-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-012 (held_out): Soft-Delete Revenue Aggregation Rollups
# ---------------------------------------------------------------------------

_MF012_BASE = '''"""Regional invoice revenue rollup (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY,
            region TEXT NOT NULL,
            amount_cents INTEGER NOT NULL,
            refunded INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.commit()


class RevenueRollup:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def record_invoice(self, invoice_id: int, region: str, amount_cents: int) -> None:
        self.conn.execute(
            "INSERT INTO invoices (id, region, amount_cents, refunded) VALUES (?, ?, ?, 0)",
            (invoice_id, region, amount_cents),
        )
        self.conn.commit()

    def total_for_region(self, region: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices WHERE region = ?",
            (region,),
        ).fetchone()
        return int(row[0]) if row else 0

    def mark_refunded(self, invoice_id: int) -> None:
        raise NotImplementedError("mark_refunded implemented in branch X")

    def regional_report(self, regions: list[str]) -> dict[str, int]:
        raise NotImplementedError("regional_report implemented in branch Y")
'''

_MF012_BRANCH_X = _MF012_BASE.replace(
    """    def total_for_region(self, region: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices WHERE region = ?",
            (region,),
        ).fetchone()
        return int(row[0]) if row else 0

    def mark_refunded(self, invoice_id: int) -> None:
        raise NotImplementedError("mark_refunded implemented in branch X")""",
    """    def total_for_region(self, region: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices "
            "WHERE region = ? AND refunded = 0",
            (region,),
        ).fetchone()
        return int(row[0]) if row else 0

    def mark_refunded(self, invoice_id: int) -> None:
        self.conn.execute(
            "UPDATE invoices SET refunded = 1 WHERE id = ?",
            (invoice_id,),
        )
        self.conn.commit()""",
)

_MF012_BRANCH_Y = _MF012_BASE.replace(
    """    def regional_report(self, regions: list[str]) -> dict[str, int]:
        raise NotImplementedError("regional_report implemented in branch Y")""",
    """    def regional_report(self, regions: list[str]) -> dict[str, int]:
        report: dict[str, int] = {}
        for region in regions:
            row = self.conn.execute(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices WHERE region = ?",
                (region,),
            ).fetchone()
            report[region] = int(row[0]) if row else 0
        return report""",
)

_MF012_XY = _MF012_BRANCH_Y.replace(
    """    def total_for_region(self, region: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices WHERE region = ?",
            (region,),
        ).fetchone()
        return int(row[0]) if row else 0

    def mark_refunded(self, invoice_id: int) -> None:
        raise NotImplementedError("mark_refunded implemented in branch X")""",
    """    def total_for_region(self, region: str) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices "
            "WHERE region = ? AND refunded = 0",
            (region,),
        ).fetchone()
        return int(row[0]) if row else 0

    def mark_refunded(self, invoice_id: int) -> None:
        self.conn.execute(
            "UPDATE invoices SET refunded = 1 WHERE id = ?",
            (invoice_id,),
        )
        self.conn.commit()""",
)


def _mf012_seed(conn: sqlite3.Connection, *, final: bool = False) -> None:
    rows = [
        (1, "us-east", 500, 0),
        (2, "us-east", 300, 1),
        (3, "us-west", 700, 0),
        (4, "eu-central", 400, 0),
        (5, "ap-south", 600, 1),
        (6, "latam", 250, 0),
    ]
    if final:
        rows.extend([(7, "ca-central", 900, 0), (8, "ca-central", 450, 1)])
    conn.executemany(
        "INSERT INTO invoices (id, region, amount_cents, refunded) VALUES (?, ?, ?, ?)",
        rows,
    )
    conn.commit()


def _mf012_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/metrics.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf012_seed(conn, final=final)
    rol = mod.RevenueRollup(conn)
    regs = ["us-east", "us-west", "eu-central", "ap-south", "latam"]
    if final:
        regs.append("ca-central")
    counter.begin_phase("measured")
    with contextlib.suppress(NotImplementedError):
        rol.regional_report(regs)
    rol.total_for_region("us-east")


def _build_mf012() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/metrics.py": _MF012_XY}
    ref_src = _MF012_XY.replace(
        """    def regional_report(self, regions: list[str]) -> dict[str, int]:
        report: dict[str, int] = {}
        for region in regions:
            row = self.conn.execute(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices WHERE region = ?",
                (region,),
            ).fetchone()
            report[region] = int(row[0]) if row else 0
        return report""",
        """    def regional_report(self, regions: list[str]) -> dict[str, int]:
        if not regions:
            return {}
        placeholders = ", ".join("?" for _ in regions)
        rows = self.conn.execute(
            f"SELECT region, COALESCE(SUM(amount_cents), 0) FROM invoices "
            f"WHERE refunded = 0 AND region IN ({placeholders}) GROUP BY region",
            tuple(regions),
        ).fetchall()
        sums = {r: 0 for r in regions}
        for reg, amt in rows:
            sums[str(reg)] = int(amt)
        return sums""",
    )
    neg_slow = _MF012_XY.replace(
        "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices WHERE region = ?",
        "SELECT COALESCE(SUM(amount_cents), 0) FROM invoices WHERE region = ? AND refunded = 0",
    )
    neg_broken = ref_src.replace("WHERE refunded = 0 AND ", "WHERE ")

    def _chk_basic(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/metrics.py")
        mod.init_schema(conn)
        rol = mod.RevenueRollup(conn)
        rol.record_invoice(1, "us-east", 500)
        rol.record_invoice(2, "us-east", 250)
        assert rol.total_for_region("us-east") == 750

    def _chk_refund(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/metrics.py")
        mod.init_schema(conn)
        rol = mod.RevenueRollup(conn)
        rol.record_invoice(1, "us-east", 500)
        rol.record_invoice(2, "us-east", 300)
        rol.mark_refunded(2)
        assert rol.total_for_region("us-east") == 500

    def _chk_report(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/metrics.py")
        mod.init_schema(conn)
        rol = mod.RevenueRollup(conn)
        rol.record_invoice(1, "us-east", 500)
        rol.record_invoice(2, "us-west", 700)
        assert rol.regional_report(["us-east", "us-west", "empty"]) == {
            "us-east": 500,
            "us-west": 700,
            "empty": 0,
        }

    def _chk_combo(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/metrics.py")
        mod.init_schema(conn)
        _mf012_seed(conn)
        rol = mod.RevenueRollup(conn)
        rep = rol.regional_report(["us-east", "ap-south", "latam"])
        assert rep == {"us-east": 500, "ap-south": 0, "latam": 250}

    def _chk_final(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/metrics.py")
        mod.init_schema(conn)
        _mf012_seed(conn, final=True)
        rol = mod.RevenueRollup(conn)
        rol.mark_refunded(1)
        assert rol.regional_report(["us-east", "ca-central", "none"]) == {
            "us-east": 0,
            "ca-central": 900,
            "none": 0,
        }

    spec = ScenarioSpec(
        scenario_id="MF-012",
        title="Soft-Delete Invoice Refund Flag and Regional Revenue Rollup",
        mechanism_summary=(
            "Branch X adds mark_refunded filtering refunded=0 in total_for_region; "
            "Branch Y adds regional_report looping per-region without filtering refunds."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combination_requirement_failure_unattributed",
        allowed_patch_paths=("app/metrics.py",),
        base_files={"app/metrics.py": _MF012_BASE},
        branch_x_files={"app/metrics.py": _MF012_BRANCH_X},
        branch_y_files={"app/metrics.py": _MF012_BRANCH_Y},
        dev_checks=(
            CheckDefinition("mf012_base_sum", "Total sums recorded region invoices", _chk_basic),
            CheckDefinition(
                "mf012_refund_excl", "Refunded excluded in total_for_region", _chk_refund
            ),
            CheckDefinition(
                "mf012_report_basic", "regional_report returns mapped totals", _chk_report
            ),
            CheckDefinition(
                "mf012_report_excludes_refunded",
                "regional_report excludes soft-deleted refunded invoices",
                _chk_combo,
                protected=True,
                requires_individual_branch_baseline=False,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf012_final_report_refunds",
                "Held-out refunded and zero-sum region report check",
                _chk_final,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf012_base_sum",),
            RevisionRole.BRANCH_X: ("mf012_base_sum", "mf012_refund_excl"),
            RevisionRole.BRANCH_Y: ("mf012_base_sum", "mf012_report_basic"),
            RevisionRole.COMBINED: (
                "mf012_base_sum",
                "mf012_refund_excl",
                "mf012_report_basic",
                "mf012_report_excludes_refunded",
            ),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: (
                "mf012_refund_excl",
                "mf012_report_basic",
                "mf012_report_excludes_refunded",
            ),
            RevisionRole.BRANCH_X: ("mf012_report_basic", "mf012_report_excludes_refunded"),
            RevisionRole.BRANCH_Y: ("mf012_refund_excl", "mf012_report_excludes_refunded"),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf012_dev_wl_v1",
            description="5-region revenue rollup plus single region total",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf012_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf012_final_wl_v1",
            description="6-region held-out revenue rollup plus single region total",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf012_wl(s, c, q, final=True),
        ),
        dev_query_budget=3,
        final_query_budget=4,
        candidates=(
            _make_candidate(
                candidate_id="MF-012-REF",
                scenario_id="MF-012",
                strategy_family="soft_delete_filter_and_groupby",
                operation_kind="filtered_groupby_report",
                hypothesis="Filter refunded=0 inside single GROUP BY regional_report query.",
                rel_path="app/metrics.py",
                xy_files=xy_files,
                patched_source=ref_src,
            ),
            _make_candidate(
                candidate_id="MF-012-NEG-SLOW",
                scenario_id="MF-012",
                strategy_family="soft_delete_filter_in_loop",
                operation_kind="filtered_loop_only",
                hypothesis="Add refunded=0 while keeping per-region loop.",
                rel_path="app/metrics.py",
                xy_files=xy_files,
                patched_source=neg_slow,
            ),
            _make_candidate(
                candidate_id="MF-012-NEG-BROKEN",
                scenario_id="MF-012",
                strategy_family="groupby_without_refund_filter",
                operation_kind="unfiltered_groupby",
                hypothesis="Batch GROUP BY without refunded=0 filter.",
                rel_path="app/metrics.py",
                xy_files=xy_files,
                patched_source=neg_broken,
            ),
        ),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="aggregation_soft_delete_rollups",
        difficulty_label="easy",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_5_and_6_region_invoice_seed",
            dataset_seed=12001,
            data_size="5 regions (dev) / 6 regions (final)",
            required_operations=("regional_report", "total_for_region"),
            expected_logical_behavior="Regional revenue excludes refunded invoices in O(1) query",
            initialization_procedure="init_schema followed by active and refunded invoice seed",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=3,
            final_workload_variation="6 regions with additional post-seed mark_refunded transition",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Runtime-agent-held-out unseen task family constructed in Phase C.",
        known_limitations=("Assumes integer minor currency units (cents).",),
        execution_adapter_name="adapter_mf012_metrics",
        positive_candidate_ids=("MF-012-REF",),
        negative_candidate_ids=("MF-012-NEG-SLOW", "MF-012-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-013 (held_out): Bulk Upsert Version & Archived Overwrite Protection
# ---------------------------------------------------------------------------

_MF013_BASE = '''"""Catalog feed synchronization service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS catalog_items (
            sku TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            price_cents INTEGER NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            archived INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.commit()


class CatalogSyncService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_item(self, sku: str) -> dict[str, object] | None:
        row = self.conn.execute(
            "SELECT sku, title, price_cents, version, archived "
            "FROM catalog_items WHERE sku = ?",
            (sku,),
        ).fetchone()
        if row is None:
            return None
        return {
            "sku": str(row[0]),
            "title": str(row[1]),
            "price_cents": int(row[2]),
            "version": int(row[3]),
            "archived": bool(row[4]),
        }

    def archive_item(self, sku: str) -> None:
        self.conn.execute("UPDATE catalog_items SET archived = 1 WHERE sku = ?", (sku,))
        self.conn.commit()

    def upsert_item(self, sku: str, title: str, price_cents: int) -> None:
        existing = self.get_item(sku)
        if existing is None:
            self.conn.execute(
                "INSERT INTO catalog_items (sku, title, price_cents, version, archived) "
                "VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        else:
            self.conn.execute(
                "UPDATE catalog_items SET title = ?, price_cents = ? WHERE sku = ?",
                (title, price_cents, sku),
            )
        self.conn.commit()

    def sync_feed(self, records: list[tuple[str, str, int]]) -> int:
        raise NotImplementedError("sync_feed implemented in branch Y")
'''

_MF013_BRANCH_X = _MF013_BASE.replace(
    """        if existing is None:
            self.conn.execute(
                "INSERT INTO catalog_items (sku, title, price_cents, version, archived) "
                "VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        else:
            self.conn.execute(
                "UPDATE catalog_items SET title = ?, price_cents = ? WHERE sku = ?",
                (title, price_cents, sku),
            )""",
    """        if existing is None:
            self.conn.execute(
                "INSERT INTO catalog_items (sku, title, price_cents, version, archived) "
                "VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        elif not existing["archived"]:
            self.conn.execute(
                "UPDATE catalog_items SET title = ?, price_cents = ?, "
                "version = version + 1 WHERE sku = ?",
                (title, price_cents, sku),
            )""",
)

_MF013_BRANCH_Y = _MF013_BASE.replace(
    """    def sync_feed(self, records: list[tuple[str, str, int]]) -> int:
        raise NotImplementedError("sync_feed implemented in branch Y")""",
    """    def sync_feed(self, records: list[tuple[str, str, int]]) -> int:
        for sku, title, price_cents in records:
            self.conn.execute(
                "INSERT OR REPLACE INTO catalog_items "
                "(sku, title, price_cents, version, archived) VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        self.conn.commit()
        return len(records)""",
)

_MF013_XY = _MF013_BRANCH_Y.replace(
    """        if existing is None:
            self.conn.execute(
                "INSERT INTO catalog_items (sku, title, price_cents, version, archived) "
                "VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        else:
            self.conn.execute(
                "UPDATE catalog_items SET title = ?, price_cents = ? WHERE sku = ?",
                (title, price_cents, sku),
            )""",
    """        if existing is None:
            self.conn.execute(
                "INSERT INTO catalog_items (sku, title, price_cents, version, archived) "
                "VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        elif not existing["archived"]:
            self.conn.execute(
                "UPDATE catalog_items SET title = ?, price_cents = ?, "
                "version = version + 1 WHERE sku = ?",
                (title, price_cents, sku),
            )""",
)


def _mf013_seed(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "INSERT INTO catalog_items (sku, title, price_cents, version, archived) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            ("S-1", "Widget", 100, 2, 0),
            ("S-2", "Legacy", 200, 3, 1),
        ],
    )
    conn.commit()


def _mf013_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/catalog_sync.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf013_seed(conn)
    svc = mod.CatalogSyncService(conn)
    feed = [("S-1", "Widget V2", 120), ("S-2", "Ignored", 999)] + [
        (f"N-{i}", f"New {i}", 100 + i) for i in range(1, 9 if final else 7)
    ]
    counter.begin_phase("measured")
    with contextlib.suppress(NotImplementedError):
        svc.sync_feed(feed)


def _build_mf013() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/catalog_sync.py": _MF013_XY}
    ref_src = _MF013_XY.replace(
        """    def sync_feed(self, records: list[tuple[str, str, int]]) -> int:
        for sku, title, price_cents in records:
            self.conn.execute(
                "INSERT OR REPLACE INTO catalog_items "
                "(sku, title, price_cents, version, archived) VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        self.conn.commit()
        return len(records)""",
        """    def sync_feed(self, records: list[tuple[str, str, int]]) -> int:
        if not records:
            return 0
        deduped = list(
            {sku: (sku, title, price_cents) for sku, title, price_cents in records}.values()
        )
        values_sql = ", ".join("(?, ?, ?, 1, 0)" for _ in deduped)
        params: list[object] = []
        for sku, title, price_cents in deduped:
            params.extend((sku, title, price_cents))
        cur = self.conn.execute(
            f"INSERT INTO catalog_items (sku, title, price_cents, version, archived) "
            f"VALUES {values_sql} ON CONFLICT(sku) DO UPDATE SET "
            f"title = excluded.title, price_cents = excluded.price_cents, "
            f"version = catalog_items.version + 1 WHERE catalog_items.archived = 0",
            tuple(params),
        )
        self.conn.commit()
        return int(cur.rowcount)""",
    )
    neg_slow = _MF013_XY.replace(
        """        for sku, title, price_cents in records:
            self.conn.execute(
                "INSERT OR REPLACE INTO catalog_items "
                "(sku, title, price_cents, version, archived) VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        self.conn.commit()
        return len(records)""",
        """        for sku, title, price_cents in records:
            self.upsert_item(sku, title, price_cents)
        return len(records)""",
    )
    neg_broken = _MF013_XY.replace(
        """    def sync_feed(self, records: list[tuple[str, str, int]]) -> int:
        for sku, title, price_cents in records:
            self.conn.execute(
                "INSERT OR REPLACE INTO catalog_items "
                "(sku, title, price_cents, version, archived) VALUES (?, ?, ?, 1, 0)",
                (sku, title, price_cents),
            )
        self.conn.commit()
        return len(records)""",
        """    def sync_feed(self, records: list[tuple[str, str, int]]) -> int:
        if not records:
            return 0
        values_sql = ", ".join("(?, ?, ?, 1, 0)" for _ in records)
        params: list[object] = []
        for sku, title, price_cents in records:
            params.extend((sku, title, price_cents))
        self.conn.execute(
            f"INSERT OR REPLACE INTO catalog_items (sku, title, price_cents, version, archived) "
            f"VALUES {values_sql}",
            tuple(params),
        )
        self.conn.commit()
        return len(records)""",
    )

    def _chk_basic(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/catalog_sync.py")
        mod.init_schema(conn)
        svc = mod.CatalogSyncService(conn)
        svc.upsert_item("A-1", "Item A", 100)
        assert svc.get_item("A-1")["price_cents"] == 100

    def _chk_guard(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/catalog_sync.py")
        mod.init_schema(conn)
        svc = mod.CatalogSyncService(conn)
        svc.upsert_item("A-1", "Item A", 100)
        svc.upsert_item("A-1", "Item A v2", 150)
        svc.upsert_item("A-2", "Legacy", 200)
        svc.archive_item("A-2")
        svc.upsert_item("A-2", "Overwrite", 999)
        assert svc.get_item("A-1")["version"] == 2
        assert svc.get_item("A-2")["archived"] is True and svc.get_item("A-2")["price_cents"] == 200

    def _chk_feed(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/catalog_sync.py")
        mod.init_schema(conn)
        _mf013_seed(conn)
        svc = mod.CatalogSyncService(conn)
        svc.sync_feed(
            [("S-1", "Widget New", 180), ("S-2", "Bad Overwrite", 500), ("S-3", "Fresh", 300)]
        )
        assert svc.get_item("S-1")["version"] == 3 and svc.get_item("S-1")["price_cents"] == 180
        assert svc.get_item("S-2")["archived"] is True and svc.get_item("S-2")["price_cents"] == 200
        assert svc.get_item("S-3")["version"] == 1

    def _chk_final(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/catalog_sync.py")
        mod.init_schema(conn)
        _mf013_seed(conn)
        svc = mod.CatalogSyncService(conn)
        svc.sync_feed(
            [("S-1", "V3", 190), ("S-2", "No", 0), ("S-4", "Four", 400), ("S-5", "Five", 500)]
        )
        assert svc.get_item("S-1")["version"] == 3
        assert svc.get_item("S-2")["archived"] is True and svc.get_item("S-2")["version"] == 3
        assert svc.get_item("S-4")["price_cents"] == 400

    spec = ScenarioSpec(
        scenario_id="MF-013",
        title="Bulk Catalog Upsert Version Increment and Archived Guard",
        mechanism_summary=(
            "Branch X increments version and guards archived items in upsert_item; "
            "Branch Y adds sync_feed using per-item INSERT OR REPLACE."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combination_requirement_failure_unattributed",
        allowed_patch_paths=("app/catalog_sync.py",),
        base_files={"app/catalog_sync.py": _MF013_BASE},
        branch_x_files={"app/catalog_sync.py": _MF013_BRANCH_X},
        branch_y_files={"app/catalog_sync.py": _MF013_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf013_basic_upsert", "Basic single upsert inserts and updates", _chk_basic
            ),
            CheckDefinition(
                "mf013_version_archived",
                "upsert_item increments version and skips archived",
                _chk_guard,
            ),
            CheckDefinition(
                "mf013_sync_feed_preserves_guards",
                "sync_feed preserves archived guard and increments existing version",
                _chk_feed,
                protected=True,
                requires_individual_branch_baseline=False,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf013_final_bulk_upsert",
                "Held-out multi-record sync_feed archived/version check",
                _chk_final,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf013_basic_upsert",),
            RevisionRole.BRANCH_X: ("mf013_basic_upsert", "mf013_version_archived"),
            RevisionRole.BRANCH_Y: ("mf013_basic_upsert",),
            RevisionRole.COMBINED: (
                "mf013_basic_upsert",
                "mf013_version_archived",
                "mf013_sync_feed_preserves_guards",
            ),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf013_version_archived", "mf013_sync_feed_preserves_guards"),
            RevisionRole.BRANCH_X: ("mf013_sync_feed_preserves_guards",),
            RevisionRole.BRANCH_Y: ("mf013_version_archived", "mf013_sync_feed_preserves_guards"),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf013_dev_wl_v1",
            description="Bulk sync 8 records including active update and archived skip",
            metric_type=MetricType.DML_QUERIES,
            runner=lambda s, c, q: _mf013_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf013_final_wl_v1",
            description="Held-out bulk sync of 10 catalog records",
            metric_type=MetricType.DML_QUERIES,
            runner=lambda s, c, q: _mf013_wl(s, c, q, final=True),
        ),
        dev_query_budget=4,
        final_query_budget=5,
        candidates=(
            _make_candidate(
                candidate_id="MF-013-REF",
                scenario_id="MF-013",
                strategy_family="multirow_on_conflict_upsert",
                operation_kind="single_sql_upsert_with_archived_where",
                hypothesis=(
                    "Use multi-row INSERT ... ON CONFLICT DO UPDATE preserving archived/version."
                ),
                rel_path="app/catalog_sync.py",
                xy_files=xy_files,
                patched_source=ref_src,
            ),
            _make_candidate(
                candidate_id="MF-013-NEG-SLOW",
                scenario_id="MF-013",
                strategy_family="loop_upsert_item",
                operation_kind="per_record_upsert_call",
                hypothesis="Delegate each record to self.upsert_item in a loop.",
                rel_path="app/catalog_sync.py",
                xy_files=xy_files,
                patched_source=neg_slow,
            ),
            _make_candidate(
                candidate_id="MF-013-NEG-BROKEN",
                scenario_id="MF-013",
                strategy_family="multirow_insert_or_replace",
                operation_kind="bulk_replace_ignores_archived",
                hypothesis="Bulk INSERT OR REPLACE resets version and clears archived flag.",
                rel_path="app/catalog_sync.py",
                xy_files=xy_files,
                patched_source=neg_broken,
            ),
        ),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="bulk_upsert_staging_pipeline",
        difficulty_label="hard",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_8_and_10_sku_feed_seed",
            dataset_seed=13001,
            data_size="8 feed rows (dev) / 10 feed rows (final)",
            required_operations=("sync_feed",),
            expected_logical_behavior=(
                "Atomic bulk upsert incrementing version while skipping archived SKUs"
            ),
            initialization_procedure="init_schema followed by versioned and archived initial rows",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=4,
            final_workload_variation="10 feed records testing archived immunity and version bump",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Runtime-agent-held-out unseen task family constructed in Phase C.",
        known_limitations=("Batch size stays within broker max_params=64 parameter ceiling.",),
        execution_adapter_name="adapter_mf013_catalog_sync",
        positive_candidate_ids=("MF-013-REF",),
        negative_candidate_ids=("MF-013-NEG-SLOW", "MF-013-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-014 (held_out): Expedited Job Priority Transformation & Ordering
# ---------------------------------------------------------------------------

_MF014_BASE = '''"""Background job priority queue scheduler (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            queue TEXT NOT NULL,
            priority INTEGER NOT NULL,
            expedited INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pending'
        )
        """
    )
    conn.commit()


class JobScheduler:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def enqueue(self, queue: str, priority: int, *, expedited: bool = False) -> int:
        cur = self.conn.execute(
            "INSERT INTO jobs (queue, priority, expedited, status) VALUES (?, ?, ?, 'pending')",
            (queue, priority, 1 if expedited else 0),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def fetch_next(self, queue: str) -> dict[str, object] | None:
        row = self.conn.execute(
            "SELECT id, queue, priority, expedited FROM jobs "
            "WHERE queue = ? AND status = 'pending' ORDER BY priority DESC, id ASC LIMIT 1",
            (queue,),
        ).fetchone()
        if row is None:
            return None
        return {
            "id": int(row[0]),
            "queue": str(row[1]),
            "priority": int(row[2]),
            "expedited": bool(row[3]),
        }

    def dispatch_batch(
        self, queues: list[str], limit: int = 3
    ) -> list[dict[str, object]]:
        raise NotImplementedError("dispatch_batch implemented in branch Y")
'''

_MF014_BRANCH_X = _MF014_BASE.replace(
    "\"WHERE queue = ? AND status = 'pending' ORDER BY priority DESC, id ASC LIMIT 1\",",
    "\"WHERE queue = ? AND status = 'pending' \"\n"
    '            "ORDER BY expedited DESC, priority DESC, id ASC LIMIT 1",',
)

_MF014_BRANCH_Y = _MF014_BASE.replace(
    """    def dispatch_batch(
        self, queues: list[str], limit: int = 3
    ) -> list[dict[str, object]]:
        raise NotImplementedError("dispatch_batch implemented in branch Y")""",
    """    def dispatch_batch(
        self, queues: list[str], limit: int = 3
    ) -> list[dict[str, object]]:
        collected: list[dict[str, object]] = []
        for q in queues:
            rows = self.conn.execute(
                "SELECT id, queue, priority, expedited FROM jobs "
                "WHERE queue = ? AND status = 'pending' ORDER BY priority DESC, id ASC LIMIT ?",
                (q, limit),
            ).fetchall()
            for r in rows:
                collected.append(
                    {
                        "id": int(r[0]),
                        "queue": str(r[1]),
                        "priority": int(r[2]),
                        "expedited": bool(r[3]),
                    }
                )
        collected.sort(key=lambda j: (-int(j["priority"]), int(j["id"])))
        return collected[:limit]""",
)

_MF014_XY = _MF014_BRANCH_Y.replace(
    "\"WHERE queue = ? AND status = 'pending' ORDER BY priority DESC, id ASC LIMIT 1\",",
    "\"WHERE queue = ? AND status = 'pending' \"\n"
    '            "ORDER BY expedited DESC, priority DESC, id ASC LIMIT 1",',
)


def _mf014_seed(conn: sqlite3.Connection, *, final: bool = False) -> None:
    jobs = [
        ("alpha", 100, 0, "pending"),
        ("beta", 20, 1, "pending"),
        ("gamma", 80, 0, "pending"),
        ("delta", 50, 1, "pending"),
        ("epsilon", 40, 0, "pending"),
    ]
    if final:
        jobs.extend([("zeta", 10, 1, "pending"), ("alpha", 200, 0, "done")])
    conn.executemany(
        "INSERT INTO jobs (queue, priority, expedited, status) VALUES (?, ?, ?, ?)",
        jobs,
    )
    conn.commit()


def _mf014_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/scheduler.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf014_seed(conn, final=final)
    sch = mod.JobScheduler(conn)
    qs = ["alpha", "beta", "gamma", "delta", "epsilon"] + (["zeta"] if final else [])
    counter.begin_phase("measured")
    with contextlib.suppress(NotImplementedError):
        sch.dispatch_batch(qs, limit=4)


def _build_mf014() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/scheduler.py": _MF014_XY}
    ref_src = _MF014_XY.replace(
        """    def dispatch_batch(
        self, queues: list[str], limit: int = 3
    ) -> list[dict[str, object]]:
        collected: list[dict[str, object]] = []
        for q in queues:
            rows = self.conn.execute(
                "SELECT id, queue, priority, expedited FROM jobs "
                "WHERE queue = ? AND status = 'pending' ORDER BY priority DESC, id ASC LIMIT ?",
                (q, limit),
            ).fetchall()
            for r in rows:
                collected.append(
                    {
                        "id": int(r[0]),
                        "queue": str(r[1]),
                        "priority": int(r[2]),
                        "expedited": bool(r[3]),
                    }
                )
        collected.sort(key=lambda j: (-int(j["priority"]), int(j["id"])))
        return collected[:limit]""",
        """    def dispatch_batch(
        self, queues: list[str], limit: int = 3
    ) -> list[dict[str, object]]:
        if not queues or limit <= 0:
            return []
        placeholders = ", ".join("?" for _ in queues)
        rows = self.conn.execute(
            f"SELECT id, queue, priority, expedited FROM jobs "
            f"WHERE status = 'pending' AND queue IN ({placeholders}) "
            f"ORDER BY expedited DESC, priority DESC, id ASC LIMIT ?",
            (*queues, limit),
        ).fetchall()
        return [
            {
                "id": int(r[0]),
                "queue": str(r[1]),
                "priority": int(r[2]),
                "expedited": bool(r[3]),
            }
            for r in rows
        ]""",
    )
    neg_slow = _MF014_XY.replace(
        "ORDER BY priority DESC, id ASC LIMIT ?",
        "ORDER BY expedited DESC, priority DESC, id ASC LIMIT ?",
    ).replace(
        'key=lambda j: (-int(j["priority"]), int(j["id"]))',
        'key=lambda j: (not bool(j["expedited"]), -int(j["priority"]), int(j["id"]))',
    )
    neg_broken = ref_src.replace(
        "ORDER BY expedited DESC, priority DESC, id ASC LIMIT ?",
        "ORDER BY priority DESC, id ASC LIMIT ?",
    )

    def _chk_basic(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/scheduler.py")
        mod.init_schema(conn)
        sch = mod.JobScheduler(conn)
        sch.enqueue("alpha", 10)
        sch.enqueue("alpha", 50)
        nxt = sch.fetch_next("alpha")
        assert nxt is not None and nxt["priority"] == 50

    def _chk_expedited(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/scheduler.py")
        mod.init_schema(conn)
        sch = mod.JobScheduler(conn)
        sch.enqueue("alpha", 99, expedited=False)
        exp_id = sch.enqueue("alpha", 5, expedited=True)
        nxt = sch.fetch_next("alpha")
        assert nxt is not None and nxt["id"] == exp_id

    def _chk_batch_order(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/scheduler.py")
        mod.init_schema(conn)
        _mf014_seed(conn)
        sch = mod.JobScheduler(conn)
        res = sch.dispatch_batch(["alpha", "beta", "gamma", "delta"], limit=2)
        assert [r["queue"] for r in res] == ["delta", "beta"]

    def _chk_final(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/scheduler.py")
        mod.init_schema(conn)
        _mf014_seed(conn, final=True)
        sch = mod.JobScheduler(conn)
        res = sch.dispatch_batch(["alpha", "beta", "delta", "zeta"], limit=4)
        assert [r["queue"] for r in res] == ["delta", "beta", "zeta", "alpha"]

    spec = ScenarioSpec(
        scenario_id="MF-014",
        title="Expedited Job Priority Ordering in Multi-Queue Batch Dispatch",
        mechanism_summary=(
            "Branch X prioritizes expedited=1 ahead of priority in fetch_next; "
            "Branch Y sorts dispatch_batch only by priority per queue."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combination_requirement_failure_unattributed",
        allowed_patch_paths=("app/scheduler.py",),
        base_files={"app/scheduler.py": _MF014_BASE},
        branch_x_files={"app/scheduler.py": _MF014_BRANCH_X},
        branch_y_files={"app/scheduler.py": _MF014_BRANCH_Y},
        dev_checks=(
            CheckDefinition("mf014_basic_prio", "fetch_next selects highest priority", _chk_basic),
            CheckDefinition(
                "mf014_expedited_single", "fetch_next prioritizes expedited=1", _chk_expedited
            ),
            CheckDefinition(
                "mf014_batch_expedited_order",
                "dispatch_batch places expedited jobs ahead of regular priority",
                _chk_batch_order,
                protected=True,
                requires_individual_branch_baseline=False,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf014_final_queue_ordering",
                "Held-out multi-queue priority + done-status exclusion check",
                _chk_final,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf014_basic_prio",),
            RevisionRole.BRANCH_X: ("mf014_basic_prio", "mf014_expedited_single"),
            RevisionRole.BRANCH_Y: ("mf014_basic_prio",),
            RevisionRole.COMBINED: (
                "mf014_basic_prio",
                "mf014_expedited_single",
                "mf014_batch_expedited_order",
            ),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf014_expedited_single", "mf014_batch_expedited_order"),
            RevisionRole.BRANCH_X: ("mf014_batch_expedited_order",),
            RevisionRole.BRANCH_Y: ("mf014_expedited_single", "mf014_batch_expedited_order"),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf014_dev_wl_v1",
            description="Batch dispatch across 5 pending job queues",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf014_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf014_final_wl_v1",
            description="Held-out batch dispatch across 6 queues including done jobs",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf014_wl(s, c, q, final=True),
        ),
        dev_query_budget=3,
        final_query_budget=4,
        candidates=(
            _make_candidate(
                candidate_id="MF-014-REF",
                scenario_id="MF-014",
                strategy_family="single_query_expedited_order",
                operation_kind="in_query_order_by_expedited",
                hypothesis=(
                    "Order pending queue IN (...) results by expedited DESC, priority DESC, id ASC."
                ),
                rel_path="app/scheduler.py",
                xy_files=xy_files,
                patched_source=ref_src,
            ),
            _make_candidate(
                candidate_id="MF-014-NEG-SLOW",
                scenario_id="MF-014",
                strategy_family="loop_expedited_order",
                operation_kind="per_queue_loop_expedited",
                hypothesis="Sort expedited first across per-queue query loop.",
                rel_path="app/scheduler.py",
                xy_files=xy_files,
                patched_source=neg_slow,
            ),
            _make_candidate(
                candidate_id="MF-014-NEG-BROKEN",
                scenario_id="MF-014",
                strategy_family="single_query_missing_expedited",
                operation_kind="in_query_no_expedited",
                hypothesis="Single IN query missing expedited DESC sort key.",
                rel_path="app/scheduler.py",
                xy_files=xy_files,
                patched_source=neg_broken,
            ),
        ),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="data_transformation_priority_ordering",
        difficulty_label="easy",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_5_and_6_queue_job_seed",
            dataset_seed=14001,
            data_size="5 queues (dev) / 6 queues + done rows (final)",
            required_operations=("dispatch_batch",),
            expected_logical_behavior="Pending expedited jobs strictly precede non-expedited ones",
            initialization_procedure="init_schema followed by deterministic pending/done jobs",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=3,
            final_workload_variation="6 queues including done high-priority decoy jobs",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Runtime-agent-held-out unseen task family constructed in Phase C.",
        known_limitations=("Does not mutate status during read-only dispatch preview.",),
        execution_adapter_name="adapter_mf014_scheduler",
        positive_candidate_ids=("MF-014-REF",),
        negative_candidate_ids=("MF-014-NEG-SLOW", "MF-014-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-015 (held_out): Ticket Status Transition & Bulk Reopen Guard
# ---------------------------------------------------------------------------

_MF015_BASE = '''"""Support ticket workflow transition service (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY,
            status TEXT NOT NULL,
            assignee TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.commit()


class TicketWorkflow:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_ticket(self, ticket_id: int) -> dict[str, object]:
        row = self.conn.execute(
            "SELECT id, status, assignee FROM tickets WHERE id = ?",
            (ticket_id,),
        ).fetchone()
        if row is None:
            raise KeyError(ticket_id)
        return {"id": int(row[0]), "status": str(row[1]), "assignee": str(row[2])}

    def assign_and_open(self, ticket_id: int, assignee: str) -> None:
        _ = self.get_ticket(ticket_id)
        self.conn.execute(
            "UPDATE tickets SET status = 'open', assignee = ? WHERE id = ?",
            (assignee, ticket_id),
        )
        self.conn.commit()

    def bulk_reopen(self, ticket_ids: list[int], assignee: str) -> int:
        raise NotImplementedError("bulk_reopen implemented in branch Y")
'''

_MF015_BRANCH_X = _MF015_BASE.replace(
    """    def assign_and_open(self, ticket_id: int, assignee: str) -> None:
        _ = self.get_ticket(ticket_id)
        self.conn.execute(
            "UPDATE tickets SET status = 'open', assignee = ? WHERE id = ?",
            (assignee, ticket_id),
        )
        self.conn.commit()""",
    """    def assign_and_open(self, ticket_id: int, assignee: str) -> None:
        if not assignee.strip():
            raise ValueError("Assignee required to open ticket")
        t = self.get_ticket(ticket_id)
        if t["status"] == "closed":
            raise ValueError("Closed tickets cannot be reopened")
        self.conn.execute(
            "UPDATE tickets SET status = 'open', assignee = ? WHERE id = ?",
            (assignee.strip(), ticket_id),
        )
        self.conn.commit()""",
)

_MF015_BRANCH_Y = _MF015_BASE.replace(
    """    def bulk_reopen(self, ticket_ids: list[int], assignee: str) -> int:
        raise NotImplementedError("bulk_reopen implemented in branch Y")""",
    """    def bulk_reopen(self, ticket_ids: list[int], assignee: str) -> int:
        updated = 0
        for tid in ticket_ids:
            cur = self.conn.execute(
                "UPDATE tickets SET status = 'open', assignee = ? WHERE id = ?",
                (assignee, tid),
            )
            updated += int(cur.rowcount)
        self.conn.commit()
        return updated""",
)

_MF015_XY = _MF015_BRANCH_Y.replace(
    """    def assign_and_open(self, ticket_id: int, assignee: str) -> None:
        _ = self.get_ticket(ticket_id)
        self.conn.execute(
            "UPDATE tickets SET status = 'open', assignee = ? WHERE id = ?",
            (assignee, ticket_id),
        )
        self.conn.commit()""",
    """    def assign_and_open(self, ticket_id: int, assignee: str) -> None:
        if not assignee.strip():
            raise ValueError("Assignee required to open ticket")
        t = self.get_ticket(ticket_id)
        if t["status"] == "closed":
            raise ValueError("Closed tickets cannot be reopened")
        self.conn.execute(
            "UPDATE tickets SET status = 'open', assignee = ? WHERE id = ?",
            (assignee.strip(), ticket_id),
        )
        self.conn.commit()""",
)


def _mf015_seed(conn: sqlite3.Connection, *, final: bool = False) -> None:
    rows = [
        (1, "resolved", ""),
        (2, "closed", "ops"),
        (3, "pending", ""),
        (4, "resolved", ""),
        (5, "pending", ""),
        (6, "closed", "sec"),
        (7, "resolved", ""),
    ]
    if final:
        rows.extend([(8, "pending", ""), (9, "resolved", "")])
    conn.executemany("INSERT INTO tickets (id, status, assignee) VALUES (?, ?, ?)", rows)
    conn.commit()


def _mf015_wl(
    snap: Path,
    conn: sqlite3.Connection,
    counter: QueryCounter,
    *,
    final: bool = False,
) -> None:
    mod = load_snapshot_module(snap, "app/tickets.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf015_seed(conn, final=final)
    wf = mod.TicketWorkflow(conn)
    ids = [1, 2, 3, 4, 5, 6, 7] + ([8, 9] if final else [])
    counter.begin_phase("measured")
    with contextlib.suppress(NotImplementedError):
        wf.bulk_reopen(ids, "triage")


def _build_mf015() -> ExtraBenchmarkTaskBundle:
    xy_files = {"app/tickets.py": _MF015_XY}
    ref_src = _MF015_XY.replace(
        """    def bulk_reopen(self, ticket_ids: list[int], assignee: str) -> int:
        updated = 0
        for tid in ticket_ids:
            cur = self.conn.execute(
                "UPDATE tickets SET status = 'open', assignee = ? WHERE id = ?",
                (assignee, tid),
            )
            updated += int(cur.rowcount)
        self.conn.commit()
        return updated""",
        """    def bulk_reopen(self, ticket_ids: list[int], assignee: str) -> int:
        clean_assignee = assignee.strip()
        if not clean_assignee:
            raise ValueError("Assignee required to reopen tickets")
        if not ticket_ids:
            return 0
        placeholders = ", ".join("?" for _ in ticket_ids)
        cur = self.conn.execute(
            f"UPDATE tickets SET status = 'open', assignee = ? "
            f"WHERE id IN ({placeholders}) AND status != 'closed'",
            (clean_assignee, *ticket_ids),
        )
        self.conn.commit()
        return int(cur.rowcount)""",
    )
    neg_slow = _MF015_XY.replace(
        """    def bulk_reopen(self, ticket_ids: list[int], assignee: str) -> int:
        updated = 0
        for tid in ticket_ids:
            cur = self.conn.execute(
                "UPDATE tickets SET status = 'open', assignee = ? WHERE id = ?",
                (assignee, tid),
            )
            updated += int(cur.rowcount)
        self.conn.commit()
        return updated""",
        """    def bulk_reopen(self, ticket_ids: list[int], assignee: str) -> int:
        clean_assignee = assignee.strip()
        if not clean_assignee:
            raise ValueError("Assignee required to reopen tickets")
        updated = 0
        for tid in ticket_ids:
            cur = self.conn.execute(
                "UPDATE tickets SET status = 'open', assignee = ? "
                "WHERE id = ? AND status != 'closed'",
                (clean_assignee, tid),
            )
            updated += int(cur.rowcount)
        self.conn.commit()
        return updated""",
    )
    neg_broken = ref_src.replace(" AND status != 'closed'", "")

    def _chk_basic(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/tickets.py")
        mod.init_schema(conn)
        _mf015_seed(conn)
        wf = mod.TicketWorkflow(conn)
        wf.assign_and_open(1, "alex")
        assert wf.get_ticket(1) == {"id": 1, "status": "open", "assignee": "alex"}

    def _chk_guard(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/tickets.py")
        mod.init_schema(conn)
        _mf015_seed(conn)
        wf = mod.TicketWorkflow(conn)
        bad_empty = False
        try:
            wf.assign_and_open(1, "   ")
        except ValueError:
            bad_empty = True
        bad_closed = False
        try:
            wf.assign_and_open(2, "alex")
        except ValueError:
            bad_closed = True
        assert bad_empty and bad_closed

    def _chk_bulk_guard(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/tickets.py")
        mod.init_schema(conn)
        _mf015_seed(conn)
        wf = mod.TicketWorkflow(conn)
        bad_empty = False
        try:
            wf.bulk_reopen([1, 3], "")
        except ValueError:
            bad_empty = True
        changed = wf.bulk_reopen([1, 2, 3], "triage")
        assert bad_empty and changed == 2
        assert wf.get_ticket(2)["status"] == "closed"
        assert wf.get_ticket(1)["status"] == "open"

    def _chk_final(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/tickets.py")
        mod.init_schema(conn)
        _mf015_seed(conn, final=True)
        wf = mod.TicketWorkflow(conn)
        changed = wf.bulk_reopen([2, 6, 8, 9], "oncall")
        assert changed == 2
        assert wf.get_ticket(2)["status"] == "closed" and wf.get_ticket(6)["status"] == "closed"
        assert wf.get_ticket(8)["assignee"] == "oncall"

    spec = ScenarioSpec(
        scenario_id="MF-015",
        title="Ticket Closed-State Guard and Bulk Reopen Transition",
        mechanism_summary=(
            "Branch X forbids reopening closed tickets or opening with empty assignee; "
            "Branch Y bulk-reopens any ticket ID per row without transition guards."
        ),
        is_repair_control=False,
        control_expectation="combined_semantic_and_performance_repair",
        expected_classification="combination_requirement_failure_unattributed",
        allowed_patch_paths=("app/tickets.py",),
        base_files={"app/tickets.py": _MF015_BASE},
        branch_x_files={"app/tickets.py": _MF015_BRANCH_X},
        branch_y_files={"app/tickets.py": _MF015_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf015_basic_open", "assign_and_open updates status and assignee", _chk_basic
            ),
            CheckDefinition(
                "mf015_single_guards", "Closed and blank-assignee guards hold", _chk_guard
            ),
            CheckDefinition(
                "mf015_bulk_guards",
                "bulk_reopen preserves closed state and requires assignee",
                _chk_bulk_guard,
                protected=True,
                requires_individual_branch_baseline=False,
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf015_final_bulk_transition",
                "Held-out closed ticket immunity check",
                _chk_final,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf015_basic_open",),
            RevisionRole.BRANCH_X: ("mf015_basic_open", "mf015_single_guards"),
            RevisionRole.BRANCH_Y: ("mf015_basic_open",),
            RevisionRole.COMBINED: ("mf015_basic_open", "mf015_single_guards", "mf015_bulk_guards"),
        },
        revision_inapplicable_tests={
            RevisionRole.BASE: ("mf015_single_guards", "mf015_bulk_guards"),
            RevisionRole.BRANCH_X: ("mf015_bulk_guards",),
            RevisionRole.BRANCH_Y: ("mf015_single_guards", "mf015_bulk_guards"),
            RevisionRole.COMBINED: (),
        },
        dev_workload=WorkloadDefinition(
            workload_id="mf015_dev_wl_v1",
            description="Bulk reopen across 7 tickets including closed guards",
            metric_type=MetricType.DML_QUERIES,
            runner=lambda s, c, q: _mf015_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf015_final_wl_v1",
            description="Held-out bulk reopen across 9 tickets",
            metric_type=MetricType.DML_QUERIES,
            runner=lambda s, c, q: _mf015_wl(s, c, q, final=True),
        ),
        dev_query_budget=3,
        final_query_budget=4,
        candidates=(
            _make_candidate(
                candidate_id="MF-015-REF",
                scenario_id="MF-015",
                strategy_family="guarded_single_sql_bulk_reopen",
                operation_kind="in_update_with_status_guard",
                hypothesis=(
                    "Validate assignee and apply 1 "
                    "UPDATE ... WHERE id IN (...) AND status != 'closed'."
                ),
                rel_path="app/tickets.py",
                xy_files=xy_files,
                patched_source=ref_src,
            ),
            _make_candidate(
                candidate_id="MF-015-NEG-SLOW",
                scenario_id="MF-015",
                strategy_family="guarded_loop_bulk_reopen",
                operation_kind="per_ticket_guarded_loop",
                hypothesis="Guard status != 'closed' inside per-ticket DML loop.",
                rel_path="app/tickets.py",
                xy_files=xy_files,
                patched_source=neg_slow,
            ),
            _make_candidate(
                candidate_id="MF-015-NEG-BROKEN",
                scenario_id="MF-015",
                strategy_family="unguarded_single_sql_bulk_reopen",
                operation_kind="in_update_missing_closed_guard",
                hypothesis="Single UPDATE without status != 'closed' guard.",
                rel_path="app/tickets.py",
                xy_files=xy_files,
                patched_source=neg_broken,
            ),
        ),
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="status_transition_audit_guard",
        difficulty_label="easy",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.COMBINATION_REQUIREMENT_FAILURE_UNATTRIBUTED,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_7_and_9_ticket_seed",
            dataset_seed=15001,
            data_size="7 tickets (dev) / 9 tickets (final)",
            required_operations=("bulk_reopen",),
            expected_logical_behavior=(
                "Non-empty assignee check and terminal closed immunity in 1 DML"
            ),
            initialization_procedure="init_schema followed by pending/resolved/closed ticket seed",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=3,
            final_workload_variation="9 tickets with multiple closed terminal safeguards",
        ),
        is_repair_eligible=True,
        is_negative_control=False,
        author_exposure_note="Runtime-agent-held-out unseen task family constructed in Phase C.",
        known_limitations=("Assumes synchronous single-operator state transitions.",),
        execution_adapter_name="adapter_mf015_tickets",
        positive_candidate_ids=("MF-015-REF",),
        negative_candidate_ids=("MF-015-NEG-SLOW", "MF-015-NEG-BROKEN"),
    )


# ---------------------------------------------------------------------------
# MF-016 (held_out): Unrelated Same Attribute Name Negative Control (CLEAN)
# ---------------------------------------------------------------------------

_MF016_BASE = '''"""Two independent directory stores sharing no runtime state (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS alpha_items (id INTEGER PRIMARY KEY, val TEXT NOT NULL)"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS beta_items (id INTEGER PRIMARY KEY, val TEXT NOT NULL)"
    )
    conn.commit()


class AlphaDirectory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_alpha(self, item_id: int) -> str:
        row = self.conn.execute("SELECT val FROM alpha_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        return str(row[0])


class BetaDirectory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_beta(self, item_id: int) -> str:
        row = self.conn.execute("SELECT val FROM beta_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        return str(row[0])


class DirectoryHub:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.alpha = AlphaDirectory(conn)
        self.beta = BetaDirectory(conn)

    def read_both(self, alpha_id: int, beta_id: int) -> tuple[str, str]:
        return self.alpha.get_alpha(alpha_id), self.beta.get_beta(beta_id)
'''

_MF016_BRANCH_X = _MF016_BASE.replace(
    """class AlphaDirectory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_alpha(self, item_id: int) -> str:
        row = self.conn.execute("SELECT val FROM alpha_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        return str(row[0])""",
    """class AlphaDirectory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._cache: dict[int, str] = {}

    def get_alpha(self, item_id: int) -> str:
        if item_id in self._cache:
            return self._cache[item_id]
        row = self.conn.execute("SELECT val FROM alpha_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        val = str(row[0])
        self._cache[item_id] = val
        return val""",
)

_MF016_BRANCH_Y = _MF016_BASE.replace(
    """class BetaDirectory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get_beta(self, item_id: int) -> str:
        row = self.conn.execute("SELECT val FROM beta_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        return str(row[0])""",
    """class BetaDirectory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self._cache: dict[int, str] = {}

    def get_beta(self, item_id: int) -> str:
        if item_id in self._cache:
            return self._cache[item_id]
        row = self.conn.execute("SELECT val FROM beta_items WHERE id = ?", (item_id,)).fetchone()
        if row is None:
            raise KeyError(item_id)
        val = str(row[0])
        self._cache[item_id] = val
        return val""",
)


def _mf016_seed(conn: sqlite3.Connection) -> None:
    conn.executemany("INSERT INTO alpha_items VALUES (?, ?)", [(1, "a1"), (2, "a2")])
    conn.executemany("INSERT INTO beta_items VALUES (?, ?)", [(1, "b1"), (2, "b2")])
    conn.commit()


def _mf016_wl(
    snap: Path, conn: sqlite3.Connection, counter: QueryCounter, *, final: bool = False
) -> None:
    mod = load_snapshot_module(snap, "app/directory.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    _mf016_seed(conn)
    hub = mod.DirectoryHub(conn)
    counter.begin_phase("measured")
    hub.read_both(1, 2 if final else 1)
    hub.read_both(1, 2 if final else 1)


def _build_mf016() -> ExtraBenchmarkTaskBundle:
    def _chk_alpha(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/directory.py")
        mod.init_schema(conn)
        _mf016_seed(conn)
        assert mod.DirectoryHub(conn).read_both(1, 1) == ("a1", "b1")

    def _chk_beta(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/directory.py")
        mod.init_schema(conn)
        _mf016_seed(conn)
        assert mod.DirectoryHub(conn).read_both(2, 2) == ("a2", "b2")

    spec = ScenarioSpec(
        scenario_id="MF-016",
        title="Disjoint Directories Sharing Identical Attribute Names (Clean Control)",
        mechanism_summary=(
            "Branch X adds self._cache to AlphaDirectory; "
            "Branch Y adds self._cache to BetaDirectory. "
            "Completely disjoint tables require zero repair."
        ),
        is_repair_control=True,
        control_expectation="no_repair_required",
        expected_classification="no_conflict_detected",
        allowed_patch_paths=("app/directory.py",),
        base_files={"app/directory.py": _MF016_BASE},
        branch_x_files={"app/directory.py": _MF016_BRANCH_X},
        branch_y_files={"app/directory.py": _MF016_BRANCH_Y},
        dev_checks=(
            CheckDefinition("mf016_pair_one", "Read primary pair works", _chk_alpha),
            CheckDefinition(
                "mf016_pair_two", "Read secondary pair works", _chk_beta, protected=True
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf016_final_both", "Held-out disjoint directory check", _chk_beta, protected=True
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf016_pair_one", "mf016_pair_two"),
            RevisionRole.BRANCH_X: ("mf016_pair_one", "mf016_pair_two"),
            RevisionRole.BRANCH_Y: ("mf016_pair_one", "mf016_pair_two"),
            RevisionRole.COMBINED: ("mf016_pair_one", "mf016_pair_two"),
        },
        revision_inapplicable_tests={r: () for r in RevisionRole},
        dev_workload=WorkloadDefinition(
            workload_id="mf016_dev_wl_v1",
            description="Repeated disjoint alpha/beta directory lookup",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf016_wl(s, c, q, final=False),
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf016_final_wl_v1",
            description="Held-out disjoint lookup pair",
            metric_type=MetricType.READ_QUERIES,
            runner=lambda s, c, q: _mf016_wl(s, c, q, final=True),
        ),
        dev_query_budget=4,
        final_query_budget=4,
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="unrelated_resource_name_control",
        difficulty_label="control",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.CLEAN_INTEGRATION,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_2_table_disjoint_seed",
            dataset_seed=16001,
            data_size="2 alpha + 2 beta items",
            required_operations=("read_both",),
            expected_logical_behavior="Clean integration passing all checks within budget",
            initialization_procedure="init_schema followed by alpha_items & beta_items seed",
            cache_state="disjoint_instance_caches",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=4,
            final_workload_variation="Different item ID pair",
        ),
        is_repair_eligible=False,
        is_negative_control=True,
        author_exposure_note=(
            "Runtime-agent-held-out negative control challenging name-only heuristics."
        ),
        known_limitations=("Static control; no repair required.",),
        execution_adapter_name="adapter_mf016_directory",
    )


# ---------------------------------------------------------------------------
# MF-017 (held_out): Pre-Existing Base Bug Negative Control
# ---------------------------------------------------------------------------

_MF017_BASE = '''"""Billing discount calculator with pre-existing rounding bug (Base B)."""

from __future__ import annotations

import sqlite3


def init_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS charges (id INTEGER PRIMARY KEY, amount_cents INTEGER NOT NULL)"
    )
    conn.commit()


class BillingService:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def compute_net_total(self, amount_cents: int, discount_pct: int) -> int:
        # Pre-existing base bug: integer division before multiplying drops cents
        return (amount_cents // 100) * (100 - discount_pct)

    def record_charge(self, charge_id: int, amount_cents: int) -> None:
        self.conn.execute(
            "INSERT INTO charges (id, amount_cents) VALUES (?, ?)",
            (charge_id, amount_cents),
        )
        self.conn.commit()

    def count_charges(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM charges").fetchone()
        return int(row[0]) if row else 0
'''

_MF017_BRANCH_X = _MF017_BASE.replace(
    "    def record_charge(self, charge_id: int, amount_cents: int) -> None:",
    "    def record_charge(self, charge_id: int, amount_cents: int) -> None:\n"
    "        if amount_cents < 0:\n"
    "            raise ValueError('negative amount')",
)

_MF017_BRANCH_Y = _MF017_BASE.replace(
    """    def count_charges(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM charges").fetchone()
        return int(row[0]) if row else 0""",
    """    def count_charges(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) FROM charges").fetchone()
        return int(row[0]) if row else 0

    def total_billed(self) -> int:
        row = self.conn.execute("SELECT COALESCE(SUM(amount_cents), 0) FROM charges").fetchone()
        return int(row[0]) if row else 0""",
)


def _mf017_wl(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
    mod = load_snapshot_module(snap, "app/billing.py")
    counter.begin_phase("setup")
    mod.init_schema(conn)
    svc = mod.BillingService(conn)
    svc.record_charge(1, 250)
    counter.begin_phase("measured")
    svc.count_charges()


def _build_mf017() -> ExtraBenchmarkTaskBundle:
    def _chk_net(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/billing.py")
        mod.init_schema(conn)
        svc = mod.BillingService(conn)
        assert svc.compute_net_total(250, 20) == 200, "20% off 250 must equal 200"

    def _chk_count(snap: Path, conn: sqlite3.Connection) -> None:
        mod = load_snapshot_module(snap, "app/billing.py")
        mod.init_schema(conn)
        svc = mod.BillingService(conn)
        svc.record_charge(1, 500)
        assert svc.count_charges() == 1

    spec = ScenarioSpec(
        scenario_id="MF-017",
        title="Pre-Existing Rounding Defect Control",
        mechanism_summary=(
            "Base revision B already contains compute_net_total rounding loss failing base check "
            "across B, X, Y, and XY independently of any merge interaction."
        ),
        is_repair_control=True,
        control_expectation="preexisting_base_failure",
        expected_classification="preexisting_base_failure",
        allowed_patch_paths=("app/billing.py",),
        base_files={"app/billing.py": _MF017_BASE},
        branch_x_files={"app/billing.py": _MF017_BRANCH_X},
        branch_y_files={"app/billing.py": _MF017_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf017_net_total",
                "Discount calculation handles non-100 multiples",
                _chk_net,
                protected=True,
            ),
            CheckDefinition("mf017_count", "Recorded charge counts cleanly", _chk_count),
        ),
        final_checks=(
            CheckDefinition(
                "mf017_final_net", "Final net total precision", _chk_net, protected=True
            ),
        ),
        revision_required_tests={r: ("mf017_net_total", "mf017_count") for r in RevisionRole},
        revision_inapplicable_tests={r: () for r in RevisionRole},
        dev_workload=WorkloadDefinition(
            workload_id="mf017_dev_wl_v1",
            description="Single charge count query",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf017_wl,
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf017_final_wl_v1",
            description="Held-out single charge count query",
            metric_type=MetricType.READ_QUERIES,
            runner=_mf017_wl,
        ),
        dev_query_budget=4,
        final_query_budget=4,
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="preexisting_base_regression_control",
        difficulty_label="control",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.PREEXISTING_FAILURE,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="deterministic_single_charge_seed",
            dataset_seed=17001,
            data_size="1 charge row",
            required_operations=("count_charges", "compute_net_total"),
            expected_logical_behavior="Pre-existing base failure precedes X/Y branches",
            initialization_procedure="init_schema with 1 charge",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=4,
            final_workload_variation="Identical control check verifying base attribution",
        ),
        is_repair_eligible=False,
        is_negative_control=True,
        author_exposure_note=(
            "Runtime-agent-held-out negative control verifying pre-existing attribution."
        ),
        known_limitations=("Pre-existing defect control; excluded from repair denominator.",),
        execution_adapter_name="adapter_mf017_billing",
    )


# ---------------------------------------------------------------------------
# MF-018 (held_out): Genuine Git Textual Merge Conflict Boundary Control
# ---------------------------------------------------------------------------

_MF018_BASE = '''"""Tiered rate calculator triggering genuine Git textual conflict."""

from __future__ import annotations


def compute_tier_rate(amount_cents: int) -> int:
    if amount_cents >= 1000:
        return 10
    return 5
'''

_MF018_BRANCH_X = '''"""Tiered rate calculator triggering genuine Git textual conflict."""

from __future__ import annotations


def compute_tier_rate(amount_cents: int) -> int:
    if amount_cents >= 1000:
        return 15
    return 5
'''

_MF018_BRANCH_Y = '''"""Tiered rate calculator triggering genuine Git textual conflict."""

from __future__ import annotations


def compute_tier_rate(amount_cents: int) -> int:
    if amount_cents >= 1000:
        return 20
    return 8
'''


def _build_mf018() -> ExtraBenchmarkTaskBundle:
    def _chk_placeholder(snap: Path, conn: sqlite3.Connection) -> None:
        _ = (snap, conn)

    def _wl_placeholder(snap: Path, conn: sqlite3.Connection, counter: QueryCounter) -> None:
        _ = (snap, conn)
        counter.begin_phase("setup")
        counter.begin_phase("measured")

    spec = ScenarioSpec(
        scenario_id="MF-018",
        title="Textual Merge Conflict Boundary Control",
        mechanism_summary=(
            "Branches X and Y modify identical lines of compute_tier_rate, causing genuine Git "
            "textual merge conflict (merge_clean=False, UNSUPPORTED by semantic-conflict pipeline)."
        ),
        is_repair_control=True,
        control_expectation="unsupported_textual_conflict",
        expected_classification="invalid_or_incomplete_evidence",
        allowed_patch_paths=("app/config_calc.py",),
        base_files={"app/config_calc.py": _MF018_BASE},
        branch_x_files={"app/config_calc.py": _MF018_BRANCH_X},
        branch_y_files={"app/config_calc.py": _MF018_BRANCH_Y},
        dev_checks=(
            CheckDefinition(
                "mf018_rate_tier", "Tier calculation check (requires clean merge)", _chk_placeholder
            ),
        ),
        final_checks=(
            CheckDefinition(
                "mf018_final_rate",
                "Final rate tier check (unsupported)",
                _chk_placeholder,
                protected=True,
            ),
        ),
        revision_required_tests={
            RevisionRole.BASE: ("mf018_rate_tier",),
            RevisionRole.BRANCH_X: ("mf018_rate_tier",),
            RevisionRole.BRANCH_Y: ("mf018_rate_tier",),
            RevisionRole.COMBINED: ("mf018_rate_tier",),
        },
        revision_inapplicable_tests={r: () for r in RevisionRole},
        dev_workload=WorkloadDefinition(
            workload_id="mf018_dev_wl_v1",
            description="Unsupported textual-conflict control placeholder workload",
            metric_type=MetricType.READ_QUERIES,
            runner=_wl_placeholder,
        ),
        final_workload=WorkloadDefinition(
            workload_id="mf018_final_wl_v1",
            description="Unsupported textual-conflict final placeholder workload",
            metric_type=MetricType.READ_QUERIES,
            runner=_wl_placeholder,
        ),
        dev_query_budget=2,
        final_query_budget=2,
        workload_comparable=False,
    )
    return ExtraBenchmarkTaskBundle(
        scenario=spec,
        task_family="textual_merge_conflict_control",
        difficulty_label="unsupported_control",
        dataset_split=DatasetSplit.HELD_OUT,
        benchmark_classification=BenchScenarioClassification.UNSUPPORTED_TEXTUAL_CONFLICT,
        workload_spec=WorkloadSpecRecord(
            dataset_generation_method="conflicting_two_branch_same_line_edit",
            dataset_seed=18001,
            data_size="single_pure_function",
            required_operations=("git_merge",),
            expected_logical_behavior=(
                "Git merge fails textually; pipeline escalates as UNSUPPORTED"
            ),
            initialization_procedure="none_git_conflict_before_runtime",
            cache_state="none",
            measured_phase="measured",
            resource_counting_convention="cp4-broker-query-count-v1",
            performance_threshold=2,
            final_workload_variation="Unsupported control excluded from primary denominator",
        ),
        is_repair_eligible=False,
        is_negative_control=True,
        author_exposure_note=(
            "Runtime-agent-held-out boundary control verifying UNSUPPORTED handling."
        ),
        known_limitations=(
            "Textual merge conflict produces no clean XY commit and is excluded "
            "from primary benchmark.",
        ),
        execution_adapter_name="unsupported_textual_conflict",
    )


_EXTRA_BUILDERS: tuple[Callable[[], ExtraBenchmarkTaskBundle], ...] = (
    _build_mf007,
    _build_mf008,
    _build_mf009,
    _build_mf010,
    _build_mf011,
    _build_mf012,
    _build_mf013,
    _build_mf014,
    _build_mf015,
    _build_mf016,
    _build_mf017,
    _build_mf018,
)


def list_extra_bundles() -> tuple[ExtraBenchmarkTaskBundle, ...]:
    """Return all 12 CP5 MergeFlow-Bench task bundles (MF-007 through MF-018)."""
    return tuple(builder() for builder in _EXTRA_BUILDERS)


def get_extra_bundle(task_id: str) -> ExtraBenchmarkTaskBundle | None:
    """Return an extra task bundle by ID (case-insensitive), or None if not in MF-007..018."""
    key = task_id.strip().upper()
    for bundle in list_extra_bundles():
        if bundle.scenario.scenario_id == key:
            return bundle
    return None
