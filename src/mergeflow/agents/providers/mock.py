"""Deterministic mock model provider test double for repeatable controller verification."""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from typing import Any

from mergeflow.agents.models import (
    ModelRequest,
    ModelResponse,
    ModelUsage,
    ValidationStatus,
)
from mergeflow.agents.providers.base import (
    ModelProvider,
    ProviderCapabilities,
    parse_and_validate_response,
)
from mergeflow.errors import ProviderError, ProviderTimeoutError
from mergeflow.repository.workspace import compute_unified_diff


def _estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


def _first_authorized_file(task_context: dict[str, Any]) -> tuple[str, str]:
    sources = task_context.get("authorized_sources", {})
    if isinstance(sources, dict) and sources:
        rel_path = sorted(sources)[0]
        return str(rel_path), str(sources[rel_path])
    return "", ""


def _build_mock_adaptive_patch(
    *,
    scenario_id: str,
    rel_path: str,
    xy_src: str,
    prior_candidates: list[dict[str, Any]],
) -> tuple[str, str, str, str]:
    """Generate genuine unified diffs against authorized source from feedback history."""
    attempt = len(prior_candidates) + 1
    prior_reasons = " ".join(str(c.get("rejected_reason", "")) for c in prior_candidates)

    if scenario_id == "MF-001" and rel_path == "app/store.py":
        if attempt == 1:
            patched = xy_src.replace(
                "        return int(cur.rowcount)",
                "        self._price_cache.clear()\n        return int(cur.rowcount)",
            )
            diff = compute_unified_diff({rel_path: xy_src}, {rel_path: patched})
            return (
                "mock_attempt_1_full_clear",
                "Clear entire _price_cache after bulk update to prevent stale reads.",
                diff,
                "Conservative full cache flush may increase post-bulk cache misses.",
            )
        patched = xy_src.replace(
            "        cur = self.conn.execute(\n"
            '            "UPDATE products SET price_cents = price_cents + ? WHERE category = ?",\n'
            "            (delta_cents, category),\n"
            "        )\n"
            "        self.conn.commit()\n"
            "        return int(cur.rowcount)",
            "        updated_ids = self.list_category_ids(category)\n"
            "        cur = self.conn.execute(\n"
            '            "UPDATE products SET price_cents = price_cents + ? WHERE category = ?",\n'
            "            (delta_cents, category),\n"
            "        )\n"
            "        self.conn.commit()\n"
            "        for pid in updated_ids:\n"
            "            self._price_cache.pop(pid, None)\n"
            "        return int(cur.rowcount)",
        )
        diff = compute_unified_diff({rel_path: xy_src}, {rel_path: patched})
        hyp = (
            "Adapt after over-budget flush failure: invalidate only affected category product IDs."
            if "budget" in prior_reasons.lower() or prior_candidates
            else "Selectively invalidate updated category product IDs in _price_cache."
        )
        return (
            f"mock_attempt_{attempt}_selective_pop",
            hyp,
            diff,
            "Preserves cached prices for untouched categories while removing stale entries.",
        )

    if scenario_id == "MF-002" and rel_path == "app/orders.py":
        old_fn = (
            "    def _attach_items("
            "self, orders: list[dict[str, object]]) -> list[dict[str, object]]:\n"
            "        if not orders:\n"
            "            return []\n"
            '        by_id = {int(order["id"]): order for order in orders}\n'
            '        placeholders = ",".join("?" for _ in by_id)\n'
            "        rows = self.conn.execute(\n"
            '            f"SELECT order_id, sku, qty FROM order_items "\n'
            '            f"WHERE order_id IN ({placeholders}) ORDER BY id ASC",\n'
            "            tuple(by_id.keys()),\n"
            "        ).fetchall()\n"
            "        grouped: dict[int, list[dict[str, object]]] = {}\n"
            "        for order_id, sku, qty in rows:\n"
            "            grouped.setdefault(int(order_id), []).append("
            '{"sku": str(sku), "qty": int(qty)})\n'
            "        return [dict(by_id[oid], items=grouped.get(oid, [])) "
            "for oid in sorted(by_id)]"
        )
        if attempt == 1:
            loop_fn = (
                "    def _attach_items("
                "self, orders: list[dict[str, object]]) -> list[dict[str, object]]:\n"
                "        hydrated = []\n"
                "        for order in orders:\n"
                '            oid = int(order["id"])\n'
                "            rows = self.conn.execute(\n"
                '                "SELECT sku, qty FROM order_items '
                'WHERE order_id = ? ORDER BY id ASC",\n'
                "                (oid,),\n"
                "            ).fetchall()\n"
                '            items = [{"sku": str(sku), "qty": int(qty)} for sku, qty in rows]\n'
                "            hydrated.append(dict(order, items=items))\n"
                "        return hydrated"
            )
            patched = xy_src.replace(old_fn, loop_fn)
            diff = compute_unified_diff({rel_path: xy_src}, {rel_path: patched})
            return (
                "mock_attempt_1_preserve_order_loop",
                "Preserve original page order while querying child items per order.",
                diff,
                "Per-order query loop may exceed read_queries budget.",
            )
        patched = xy_src.replace(
            "        return [dict(by_id[oid], items=grouped.get(oid, [])) "
            "for oid in sorted(by_id)]",
            '        return [dict(order, items=grouped.get(int(order["id"]), [])) '
            "for order in orders]",
        )
        diff = compute_unified_diff({rel_path: xy_src}, {rel_path: patched})
        return (
            f"mock_attempt_{attempt}_batched_preserve_order",
            "Adapt after budget excess: keep SQL IN batching without re-sorting order IDs.",
            diff,
            "Two queries per page preserving priority order and zero-item orders.",
        )

    if scenario_id == "MF-003" and rel_path == "app/catalog.py":
        if attempt == 1:
            patched = xy_src.replace(
                "                if rec_row is not None:",
                "                if rec_row is not None and (\n"
                "                    not in_stock_only or bool(rec_row[4])\n"
                "                ):",
            )
            diff = compute_unified_diff({rel_path: xy_src}, {rel_path: patched})
            return (
                "mock_attempt_1_loop_stock_filter",
                "Add missing in_stock filter inside existing recommendation lookup loop.",
                diff,
                "Preserves N+1 loop; likely over read budget.",
            )
        old_tail = (
            "        hydrated = []\n"
            "        for product in products:\n"
            "            rel_rows = self.conn.execute(\n"
            '                "SELECT related_id FROM related_items WHERE product_id = ? "\n'
            '                "ORDER BY score DESC, related_id ASC",\n'
            '                (product["id"],),\n'
            "            ).fetchall()\n"
            "            recs = []\n"
            "            for (rel_id,) in rel_rows:\n"
            "                rec_row = self.conn.execute(\n"
            '                    "SELECT id, name, category, rating, in_stock '
            'FROM catalog WHERE id = ?",\n'
            "                    (int(rel_id),),\n"
            "                ).fetchone()\n"
            "                if rec_row is not None:\n"
            "                    recs.append(\n"
            "                        {\n"
            '                            "id": int(rec_row[0]),\n'
            '                            "name": str(rec_row[1]),\n'
            '                            "category": str(rec_row[2]),\n'
            '                            "rating": float(rec_row[3]),\n'
            '                            "in_stock": bool(rec_row[4]),\n'
            "                        }\n"
            "                    )\n"
            "            hydrated.append(dict(product, recommendations=recs))\n"
            "        return hydrated"
        )
        new_tail = (
            "        if not products:\n"
            "            return []\n"
            '        pids = [int(p["id"]) for p in products]\n'
            '        ph = ",".join("?" for _ in pids)\n'
            "        stock_clause = ' AND c.in_stock = 1' if in_stock_only else ''\n"
            "        rec_rows = self.conn.execute(\n"
            '            f"SELECT r.product_id, c.id, c.name, c.category, c.rating, c.in_stock "\n'
            '            f"FROM related_items r JOIN catalog c ON c.id = r.related_id "\n'
            '            f"WHERE r.product_id IN ({ph}){stock_clause} "\n'
            '            f"ORDER BY r.score DESC, c.id ASC",\n'
            "            pids,\n"
            "        ).fetchall()\n"
            "        by_prod: dict[int, list[dict[str, object]]] = {}\n"
            "        for row in rec_rows:\n"
            "            by_prod.setdefault(int(row[0]), []).append(\n"
            "                {\n"
            '                    "id": int(row[1]),\n'
            '                    "name": str(row[2]),\n'
            '                    "category": str(row[3]),\n'
            '                    "rating": float(row[4]),\n'
            '                    "in_stock": bool(row[5]),\n'
            "                }\n"
            "            )\n"
            '        return [dict(p, recommendations=by_prod.get(int(p["id"]), [])) '
            "for p in products]"
        )
        patched = xy_src.replace(old_tail, new_tail)
        diff = compute_unified_diff({rel_path: xy_src}, {rel_path: patched})
        return (
            f"mock_attempt_{attempt}_batched_rec_join",
            "Replace per-product loop with single batched JOIN applying in_stock filter.",
            diff,
            "Reduces recommendation queries to 1 batched JOIN.",
        )

    if scenario_id == "MF-006" and rel_path == "app/checkout.py":
        patched = xy_src.replace(
            "        return discounted_subtotal + (raw_subtotal * rate_pct) // 100",
            "        return discounted_subtotal + (discounted_subtotal * rate_pct) // 100",
        )
        diff = compute_unified_diff({rel_path: xy_src}, {rel_path: patched})
        return (
            f"mock_attempt_{attempt}_post_discount_tax",
            "Apply tax_rate_pct to discounted_subtotal rather than raw_subtotal.",
            diff,
            "Leaves SQLite query count unchanged (2 reads).",
        )

    return (
        f"mock_attempt_{attempt}_noop",
        "No mock repair recipe matched authorized file.",
        "",
        "Unsupported mock fixture.",
    )


def _build_mock_structured_edit_pair(
    *,
    scenario_id: str,
    rel_path: str,
    xy_src: str,
    prior_candidates: list[dict[str, Any]],
) -> tuple[str, str, list[dict[str, str]], str]:
    """Build deterministic structured ``{path, old_text, new_text}`` edits for mock tests."""
    attempt = len(prior_candidates) + 1
    prior_reasons = " ".join(str(c.get("rejected_reason", "")) for c in prior_candidates)

    if scenario_id == "MF-001" and rel_path == "app/store.py":
        old_block = (
            "    def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:\n"
            "        cur = self.conn.execute(\n"
            '            "UPDATE products SET price_cents = price_cents + ? WHERE category = ?",\n'
            "            (delta_cents, category),\n"
            "        )\n"
            "        self.conn.commit()\n"
            "        return int(cur.rowcount)"
        )
        if attempt == 1:
            new_block = old_block.replace(
                "        return int(cur.rowcount)",
                "        self._price_cache.clear()\n        return int(cur.rowcount)",
            )
            return (
                "mock_attempt_1_full_clear",
                "Clear entire _price_cache after bulk update to prevent stale reads.",
                [{"path": rel_path, "old_text": old_block, "new_text": new_block}],
                "Conservative full cache flush may increase post-bulk cache misses.",
            )
        new_block = (
            "    def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:\n"
            "        updated_ids = self.list_category_ids(category)\n"
            "        cur = self.conn.execute(\n"
            '            "UPDATE products SET price_cents = price_cents + ? WHERE category = ?",\n'
            "            (delta_cents, category),\n"
            "        )\n"
            "        self.conn.commit()\n"
            "        for pid in updated_ids:\n"
            "            self._price_cache.pop(pid, None)\n"
            "        return int(cur.rowcount)"
        )
        hyp = (
            "Adapt after over-budget flush failure: invalidate only affected category product IDs."
            if "budget" in prior_reasons.lower() or prior_candidates
            else "Selectively invalidate updated category product IDs in _price_cache."
        )
        return (
            f"mock_attempt_{attempt}_selective_pop",
            hyp,
            [{"path": rel_path, "old_text": old_block, "new_text": new_block}],
            "Preserves cached prices for untouched categories while removing stale entries.",
        )

    cid, hyp, _diff, risk = _build_mock_adaptive_patch(
        scenario_id=scenario_id,
        rel_path=rel_path,
        xy_src=xy_src,
        prior_candidates=prior_candidates,
    )
    return (
        cid,
        hyp,
        [{"path": rel_path, "old_text": xy_src, "new_text": xy_src + "\n# mock edit\n"}],
        risk,
    )


def _find_catalog_anchor(
    anchor_catalog: Any, *, symbol_suffix: str, path: str | None = None
) -> dict[str, Any] | None:
    if not isinstance(anchor_catalog, list):
        return None
    for entry in anchor_catalog:
        if not isinstance(entry, dict):
            continue
        if path and entry.get("path") != path:
            continue
        sym = str(entry.get("symbol", ""))
        if sym.endswith(symbol_suffix):
            return entry
    return None


def _build_mock_ast_guided_edits(
    *,
    scenario_id: str,
    rel_path: str,
    ctx: dict[str, Any],
    prior_candidates: list[dict[str, Any]],
) -> tuple[str, str, str, list[dict[str, Any]], str]:
    """Build deterministic AST-guided edit payload from active anchor_catalog."""
    attempt = len(prior_candidates) + 1
    parent_cid = str(ctx.get("active_parent_candidate_id", "XY"))
    catalog = ctx.get("anchor_catalog", [])
    prior_reasons = " ".join(str(c.get("rejected_reason", "")) for c in prior_candidates)

    if scenario_id == "MF-001":
        anc = _find_catalog_anchor(
            catalog, symbol_suffix=".apply_bulk_adjustment", path="app/store.py"
        )
        if anc is not None:
            if attempt == 1:
                src = (
                    "def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:\n"
                    "    cur = self.conn.execute(\n"
                    '        "UPDATE products SET price_cents = price_cents + ? "\n'
                    '        "WHERE category = ?",\n'
                    "        (delta_cents, category),\n"
                    "    )\n"
                    "    self.conn.commit()\n"
                    "    self._price_cache.clear()\n"
                    "    return int(cur.rowcount)"
                )
                return (
                    "mock_ast_1_full_clear",
                    "Clear entire _price_cache after bulk update to fix stale reads.",
                    "Full cache clear guarantees freshness on all cached reads.",
                    [
                        {
                            "path": anc["path"],
                            "anchor_id": anc["anchor_id"],
                            "expected_source_sha256": anc["expected_source_sha256"],
                            "operation": "replace_method",
                            "replacement_source": src,
                        }
                    ],
                    "Full cache flush may exceed read budget on untouched categories.",
                )
            src = (
                "def apply_bulk_adjustment(self, category: str, delta_cents: int) -> int:\n"
                "    updated_ids = self.list_category_ids(category)\n"
                "    cur = self.conn.execute(\n"
                '        "UPDATE products SET price_cents = price_cents + ? "\n'
                '        "WHERE category = ?",\n'
                "        (delta_cents, category),\n"
                "    )\n"
                "    self.conn.commit()\n"
                "    for pid in updated_ids:\n"
                "        self._price_cache.pop(pid, None)\n"
                "    return int(cur.rowcount)"
            )
            hyp = (
                f"Refine parent {parent_cid}: invalidate only updated category product IDs."
                if "budget" in prior_reasons.lower() or parent_cid != "XY"
                else "Selectively pop updated category IDs from _price_cache."
            )
            return (
                f"mock_ast_{attempt}_selective_pop",
                hyp,
                "Targeted key eviction preserves untouched cached category entries.",
                [
                    {
                        "path": anc["path"],
                        "anchor_id": anc["anchor_id"],
                        "expected_source_sha256": anc["expected_source_sha256"],
                        "operation": "replace_method",
                        "replacement_source": src,
                    }
                ],
                "Minimal cache eviction risk.",
            )

    if scenario_id == "MF-002":
        anc = _find_catalog_anchor(catalog, symbol_suffix="._attach_items", path="app/orders.py")
        if anc is not None:
            src = (
                "def _attach_items(\n"
                "    self, orders: list[dict[str, object]]\n"
                ") -> list[dict[str, object]]:\n"
                "    if not orders:\n"
                "        return []\n"
                '    by_id = {int(order["id"]): order for order in orders}\n'
                '    placeholders = ",".join("?" for _ in by_id)\n'
                "    rows = self.conn.execute(\n"
                '        f"SELECT order_id, sku, qty FROM order_items "\n'
                '        f"WHERE order_id IN ({placeholders}) ORDER BY id ASC",\n'
                "        tuple(by_id.keys()),\n"
                "    ).fetchall()\n"
                "    grouped: dict[int, list[dict[str, object]]] = {}\n"
                "    for order_id, sku, qty in rows:\n"
                '        entry = {"sku": str(sku), "qty": int(qty)}\n'
                "        grouped.setdefault(int(order_id), []).append(entry)\n"
                "    return [\n"
                '        dict(order, items=grouped.get(int(order["id"]), [])) for order in orders\n'
                "    ]"
            )
            return (
                f"mock_ast_{attempt}_batched_preserve_order",
                "Preserve original priority order after batched item fetch.",
                "Iterate over original orders list while indexing grouped items.",
                [
                    {
                        "path": anc["path"],
                        "anchor_id": anc["anchor_id"],
                        "expected_source_sha256": anc["expected_source_sha256"],
                        "operation": "replace_method",
                        "replacement_source": src,
                    }
                ],
                "Minimal risk.",
            )

    if scenario_id == "MF-006":
        anc = _find_catalog_anchor(
            catalog, symbol_suffix=".calculate_total", path="app/checkout.py"
        )
        if anc is not None:
            src = (
                "def calculate_total(self, subtotal_cents: int, sku: str, region: str) -> int:\n"
                "    row_d = self.conn.execute(\n"
                '        "SELECT pct FROM discounts WHERE sku = ?", (sku,)\n'
                "    ).fetchone()\n"
                "    discount_pct = int(row_d[0]) if row_d else 0\n"
                "    row_t = self.conn.execute(\n"
                '        "SELECT rate_pct FROM tax_rates WHERE region = ?", (region,)\n'
                "    ).fetchone()\n"
                "    rate_pct = int(row_t[0]) if row_t else 0\n"
                "    discounted = subtotal_cents - (subtotal_cents * discount_pct) // 100\n"
                "    return discounted + (discounted * rate_pct) // 100"
            )
            return (
                f"mock_ast_{attempt}_post_discount_tax",
                "Compute regional tax on discounted_subtotal rather than raw subtotal.",
                "Apply rate_pct multiplier to discounted_subtotal.",
                [
                    {
                        "path": anc["path"],
                        "anchor_id": anc["anchor_id"],
                        "expected_source_sha256": anc["expected_source_sha256"],
                        "operation": "replace_method",
                        "replacement_source": src,
                    }
                ],
                "Minimal risk.",
            )

    if scenario_id == "MF-009":
        anc = _find_catalog_anchor(
            catalog, symbol_suffix=".validate_cart_coupons", path="app/codes.py"
        )
        if anc is not None:
            src = (
                "def validate_cart_coupons(self, codes: list[str]) -> dict[str, int]:\n"
                "    if not codes:\n"
                "        return {}\n"
                "    norm_pairs = [(orig, self.normalize_code(orig)) for orig in codes]\n"
                "    unique_keys = sorted({norm for _, norm in norm_pairs})\n"
                '    placeholders = ", ".join("?" for _ in unique_keys)\n'
                "    rows = self.conn.execute(\n"
                '        f"SELECT code, discount_pct FROM coupons "\n'
                '        f"WHERE active = 1 AND code IN ({placeholders})",\n'
                "        tuple(unique_keys),\n"
                "    ).fetchall()\n"
                "    found = {str(r[0]): int(r[1]) for r in rows}\n"
                "    return {orig: found[norm] for orig, norm in norm_pairs if norm in found}"
            )
            return (
                f"mock_ast_{attempt}_norm_batch_coupons",
                "Normalize codes via normalize_code() and batch validate in 1 SQL.",
                "Canonical uppercase lookup across active coupons.",
                [
                    {
                        "path": anc["path"],
                        "anchor_id": anc["anchor_id"],
                        "expected_source_sha256": anc["expected_source_sha256"],
                        "operation": "replace_method",
                        "replacement_source": src,
                    }
                ],
                "Minimal risk.",
            )

    if scenario_id == "MF-012":
        anc = _find_catalog_anchor(catalog, symbol_suffix=".regional_report", path="app/metrics.py")
        if anc is not None:
            src = (
                "def regional_report(self, regions: list[str]) -> dict[str, int]:\n"
                "    if not regions:\n"
                "        return {}\n"
                '    placeholders = ", ".join("?" for _ in regions)\n'
                "    rows = self.conn.execute(\n"
                '        f"SELECT region, COALESCE(SUM(amount_cents), 0) FROM invoices "\n'
                '        f"WHERE refunded = 0 AND region IN ({placeholders}) GROUP BY region",\n'
                "        tuple(regions),\n"
                "    ).fetchall()\n"
                "    sums = {r: 0 for r in regions}\n"
                "    for reg, amt in rows:\n"
                "        sums[str(reg)] = int(amt)\n"
                "    return sums"
            )
            return (
                f"mock_ast_{attempt}_refund_filtered_rollup",
                "Filter refunded = 0 and group regional revenue in 1 SQL query.",
                "Soft-delete excluded rollup.",
                [
                    {
                        "path": anc["path"],
                        "anchor_id": anc["anchor_id"],
                        "expected_source_sha256": anc["expected_source_sha256"],
                        "operation": "replace_method",
                        "replacement_source": src,
                    }
                ],
                "Minimal risk.",
            )

    if scenario_id == "MF-014":
        anc = _find_catalog_anchor(
            catalog, symbol_suffix=".dispatch_batch", path="app/scheduler.py"
        )
        if anc is not None:
            src = (
                "def dispatch_batch(\n"
                "    self, queues: list[str], limit: int = 3\n"
                ") -> list[dict[str, object]]:\n"
                "    if not queues or limit <= 0:\n"
                "        return []\n"
                '    placeholders = ", ".join("?" for _ in queues)\n'
                "    rows = self.conn.execute(\n"
                '        f"SELECT id, queue, priority, expedited FROM jobs "\n'
                "        f\"WHERE status = 'pending' AND queue IN ({placeholders}) \"\n"
                '        f"ORDER BY expedited DESC, priority DESC, id ASC LIMIT ?",\n'
                "        (*queues, limit),\n"
                "    ).fetchall()\n"
                "    return [\n"
                "        {\n"
                '            "id": int(r[0]),\n'
                '            "queue": str(r[1]),\n'
                '            "priority": int(r[2]),\n'
                '            "expedited": bool(r[3]),\n'
                "        }\n"
                "        for r in rows\n"
                "    ]"
            )
            return (
                f"mock_ast_{attempt}_expedited_batch",
                "Prioritize expedited DESC ahead of priority inside 1 IN (...) query.",
                "Preserves expedited order in single query.",
                [
                    {
                        "path": anc["path"],
                        "anchor_id": anc["anchor_id"],
                        "expected_source_sha256": anc["expected_source_sha256"],
                        "operation": "replace_method",
                        "replacement_source": src,
                    }
                ],
                "Minimal risk.",
            )

    if scenario_id == "MF-015":
        anc = _find_catalog_anchor(catalog, symbol_suffix=".bulk_reopen", path="app/tickets.py")
        if anc is not None:
            src = (
                "def bulk_reopen(self, ticket_ids: list[int], assignee: str) -> int:\n"
                "    clean_assignee = assignee.strip()\n"
                "    if not clean_assignee:\n"
                '        raise ValueError("Assignee required to reopen tickets")\n'
                "    if not ticket_ids:\n"
                "        return 0\n"
                '    placeholders = ", ".join("?" for _ in ticket_ids)\n'
                "    cur = self.conn.execute(\n"
                "        f\"UPDATE tickets SET status = 'open', assignee = ? \"\n"
                "        f\"WHERE id IN ({placeholders}) AND status != 'closed'\",\n"
                "        (clean_assignee, *ticket_ids),\n"
                "    )\n"
                "    self.conn.commit()\n"
                "    return int(cur.rowcount)"
            )
            return (
                f"mock_ast_{attempt}_guarded_bulk_reopen",
                "Guard assignee & closed status inside 1 UPDATE ... WHERE id IN (...).",
                "Preserves closed terminal ticket transition.",
                [
                    {
                        "path": anc["path"],
                        "anchor_id": anc["anchor_id"],
                        "expected_source_sha256": anc["expected_source_sha256"],
                        "operation": "replace_method",
                        "replacement_source": src,
                    }
                ],
                "Minimal risk.",
            )

    fallback = catalog[0] if isinstance(catalog, list) and catalog else {}
    return (
        f"mock_ast_{attempt}_noop",
        "Fallback AST edit",
        "No matching mock recipe.",
        [
            {
                "path": str(fallback.get("path", rel_path)),
                "anchor_id": str(fallback.get("anchor_id", "")),
                "expected_source_sha256": fallback.get("expected_source_sha256"),
                "operation": str(fallback.get("recommended_operation", "replace_method")),
                "replacement_source": str(fallback.get("signature_line", "pass")),
            }
        ],
        "Unsupported mock fixture.",
    )


class MockModelProvider(ModelProvider):
    """Deterministic engineering test double (never counted as live LLM research evidence)."""

    def __init__(
        self,
        *,
        scripted_responses: Sequence[dict[str, Any] | str | Exception] | None = None,
        mode: str = "normal",
        model_id: str = "mock-deterministic-v1",
    ) -> None:
        self._queue = list(scripted_responses) if scripted_responses is not None else []
        self._mode = mode
        self._model_id = model_id
        self._call_count = 0
        self._last_repair_diff: str | None = None

    @property
    def provider_name(self) -> str:
        return "mock"

    @property
    def is_mock(self) -> bool:
        return True

    def inspect_capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            provider_name="mock",
            is_mock=True,
            available=True,
            endpoint="in-memory://mock",
            executable_found=True,
            version="mock-v1",
            installed_models=(self._model_id,),
            disk_manifest_models=(),
            recommended_model=self._model_id,
            blocker_reason=None,
            manual_setup_commands=(),
            metadata=(("role", "deterministic_test_double_only"),),
        )

    def _auto_generate_payload(self, request: ModelRequest) -> dict[str, Any]:
        ctx = request.task_context
        scenario_id = str(ctx.get("scenario_id", "UNKNOWN"))
        rel_path, xy_src = _first_authorized_file(ctx)

        if self._mode == "timeout":
            raise ProviderTimeoutError("Simulated mock provider timeout.")
        if self._mode == "connection_failure":
            raise ProviderError("Simulated mock provider connection error.")
        if self._mode == "invalid_json":
            return {"__raw_text__": "{not_valid_json::"}
        if self._mode == "missing_fields":
            return {"__raw_text__": json.dumps({"incomplete": True})}
        if self._mode == "escalate" and request.response_schema_name == "controller_action":
            return {
                "action": "escalate",
                "rationale": "Simulated explicit model escalation.",
                "arguments": {"reason": "simulated_uncertainty"},
            }
        if self._mode == "invalid_patch_path" and request.response_schema_name == "repair_response":
            return {
                "candidate_id": "bad_path_cand",
                "parent_identity": str(ctx.get("parent_ref", "")),
                "repair_hypothesis": "Attempt unauthorized edit",
                "unified_diff": ("--- a/.env\n+++ b/.env\n@@ -1 +1 @@\n-A=1\n+SECRET=hacked\n"),
                "expected_behavioral_effect": "Invalid",
                "expected_resource_effect": "None",
                "requested_development_checks": [],
                "known_risks": ["disallowed"],
            }

        if request.response_schema_name == "controller_action":
            phase = str(ctx.get("controller_phase", "investigate"))
            if phase == "investigate":
                probe_ids = ctx.get("available_diagnostic_ids", [])
                if probe_ids and not ctx.get("diagnostic_already_ran", False):
                    return {
                        "action": "request_diagnostic",
                        "rationale": "Run approved development probe before forming repair patch.",
                        "arguments": {"probe_id": probe_ids[0]},
                    }
                return {
                    "action": "inspect_source",
                    "rationale": "Proceed to hypothesis formulation from authorized evidence.",
                    "arguments": {"path": rel_path},
                }
            return {
                "action": "propose_candidate",
                "rationale": "Propose original repair candidate targeting identified root cause.",
                "arguments": {},
            }

        if request.response_schema_name == "investigation_response":
            top = ctx.get("top_interaction") or {}
            x_sym = top.get("branch_x_symbol", f"{rel_path}:branch_x")
            y_sym = top.get("branch_y_symbol", f"{rel_path}:branch_y")
            res = top.get("shared_resource", "authorized_source")
            probe_ids = ctx.get("available_diagnostic_ids", [])
            return {
                "hypothesis_id": "HYP-AGENT-001",
                "affected_symbols": [str(x_sym), str(y_sym)],
                "suspected_resources": [str(res)],
                "evidence_references": [f"file:{rel_path}"],
                "expected_failure_mechanism": (
                    top.get("hypothesis_summary")
                    or f"Cross-branch interaction inside {rel_path} affecting dev invariants."
                ),
                "requested_diagnostic_probe": probe_ids[0] if probe_ids else None,
                "uncertainty_statement": (
                    "Static inspection and scenario dev checks observed; targeted probe or "
                    "candidate verification required to confirm mechanism."
                ),
                "observed_facts": [f"Changed file: {rel_path}"],
                "static_inferences": [f"Potential shared interaction resource: {res}"],
                "unresolved_questions": [
                    "Verify candidate fix satisfies both correctness and cost."
                ],
            }

        # repair_response or structured_edit_repair_response
        prior_candidates = [
            item
            for item in request.experiment_history
            if item.get("category") == "candidate_experiment"
        ]
        if request.response_schema_name == "ast_guided_repair_response":
            cid, hyp, mech_expl, ast_edits, risk = _build_mock_ast_guided_edits(
                scenario_id=scenario_id,
                rel_path=rel_path,
                ctx=ctx,
                prior_candidates=prior_candidates,
            )
            return {
                "candidate_id": cid,
                "parent_identity": str(ctx.get("parent_ref", "")),
                "parent_candidate_id": str(ctx.get("active_parent_candidate_id", "XY")),
                "repair_hypothesis": hyp,
                "mechanism_explanation": mech_expl,
                "edits": ast_edits,
                "expected_behavioral_effect": "Satisfy combined dev correctness invariants.",
                "expected_resource_effect": "Keep resource cost within frozen dev budget.",
                "requested_development_checks": list(ctx.get("required_dev_checks", [])),
                "known_risks": [risk],
            }
        if request.response_schema_name == "structured_edit_repair_response":
            cid, hyp, edits_list, risk = _build_mock_structured_edit_pair(
                scenario_id=scenario_id,
                rel_path=rel_path,
                xy_src=xy_src,
                prior_candidates=prior_candidates,
            )
            return {
                "candidate_id": cid,
                "parent_identity": str(ctx.get("parent_ref", "")),
                "repair_hypothesis": hyp,
                "edits": edits_list,
                "expected_behavioral_effect": "Satisfy combined dev correctness invariants.",
                "expected_resource_effect": "Keep SQLite query cost within frozen dev budget.",
                "requested_development_checks": list(ctx.get("required_dev_checks", [])),
                "known_risks": [risk],
            }
        if self._mode == "duplicate_proposal" and self._last_repair_diff:
            return {
                "candidate_id": f"dup_{self._call_count}",
                "parent_identity": str(ctx.get("parent_ref", "")),
                "repair_hypothesis": "Repeat previous patch unchanged.",
                "unified_diff": self._last_repair_diff,
                "expected_behavioral_effect": "Same as prior candidate",
                "expected_resource_effect": "Same as prior candidate",
                "requested_development_checks": [],
                "known_risks": ["duplicate"],
            }

        cid, hyp, diff, risk = _build_mock_adaptive_patch(
            scenario_id=scenario_id,
            rel_path=rel_path,
            xy_src=xy_src,
            prior_candidates=prior_candidates,
        )
        if diff:
            self._last_repair_diff = diff
        return {
            "candidate_id": cid,
            "parent_identity": str(ctx.get("parent_ref", "")),
            "repair_hypothesis": hyp,
            "unified_diff": diff or "--- a/none\n+++ b/none\n@@ -1 +1 @@\n-a\n+b\n",
            "expected_behavioral_effect": "Satisfy combined dev correctness invariants.",
            "expected_resource_effect": "Keep SQLite query cost within frozen dev budget.",
            "requested_development_checks": list(ctx.get("required_dev_checks", [])),
            "known_risks": [risk],
        }

    def generate(self, request: ModelRequest) -> ModelResponse:
        t0 = time.perf_counter()
        self._call_count += 1

        if self._queue:
            item = self._queue.pop(0)
            if isinstance(item, Exception):
                raise item
            raw_text = item if isinstance(item, str) else json.dumps(item)
        else:
            auto = self._auto_generate_payload(request)
            raw_text = auto["__raw_text__"] if "__raw_text__" in auto else json.dumps(auto)

        parsed, status, err = parse_and_validate_response(raw_text, request.response_schema_name)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        prompt_str = json.dumps(request.task_context, default=str) + request.system_instructions
        usage = ModelUsage(
            input_tokens=_estimate_tokens(prompt_str),
            output_tokens=_estimate_tokens(raw_text),
            total_tokens=_estimate_tokens(prompt_str) + _estimate_tokens(raw_text),
            usage_source="estimated",
        )
        return ModelResponse(
            request_id=request.request_id,
            provider_name=self.provider_name,
            is_mock=True,
            requested_model_id=request.model_id,
            observed_model_id=self._model_id,
            structured_output=parsed,
            raw_output=raw_text,
            finish_reason="stop" if status == ValidationStatus.VALID else "validation_error",
            latency_ms=latency_ms,
            usage=usage,
            validation_status=status,
            error_message=err,
        )
