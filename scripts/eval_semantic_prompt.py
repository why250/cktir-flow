#!/usr/bin/env python3
"""Golden-driven batch prompt evaluation & ablation harness for semantic layout plans (F4).

Reads an external ``cktir-golden-schematics`` corpus at runtime (zero vendored CC0 data),
runs ``run_plan_verify_repair_loop`` across ``cal`` or ``heldout`` splits, and computes:
  - ``pass_at_1``, ``pass_at_2``
  - ``mirror_orientation_agreement``
  - ``col_order_kendall_tau``
  - ``symmetry_pair_f1``
  - ``avg_wire_length``, ``avg_wire_bends``, ``avg_wire_crossings``
  - ``prompt_tokens_est``
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cktir.parser import load_design

from cktir_flow.layer_b import run_layer_b_pipeline
from cktir_flow.layer_b.p6_closure import _count_perp_crossings, _index_prior_hv
from cktir_flow.layer_b.rulebook import compile_system_prompt, load_semantic_rulebook
from cktir_flow.layer_b.semantic_plan import parse_semantic_plan
from cktir_flow.layer_d.orientation_audit import audit_mirror_gate_orientation


def _load_generate_semantic_plan():
    mod_name = "generate_semantic_plan"
    if mod_name in sys.modules:
        return sys.modules[mod_name]
    path = Path(__file__).resolve().with_name("generate_semantic_plan.py")
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_gen_mod = _load_generate_semantic_plan()
LlmTransport = _gen_mod.LlmTransport
run_plan_verify_repair_loop = _gen_mod.run_plan_verify_repair_loop


def kendall_tau_col_order(pred_cols: dict[str, float], gold_cols: dict[str, float]) -> float:
    """Compute Kendall-tau rank correlation of horizontal signal-flow column order across shared refs."""
    shared = sorted(set(pred_cols) & set(gold_cols))
    if len(shared) < 2:
        return 1.0
    concordant = 0
    discordant = 0
    for i in range(len(shared)):
        for j in range(i + 1, len(shared)):
            ra, rb = shared[i], shared[j]
            dp = pred_cols[ra] - pred_cols[rb]
            dg = gold_cols[ra] - gold_cols[rb]
            if abs(dp) < 1e-6 or abs(dg) < 1e-6:
                continue
            if dp * dg > 0:
                concordant += 1
            else:
                discordant += 1
    total = concordant + discordant
    return 1.0 if total == 0 else (concordant - discordant) / total


def symmetry_pair_f1(
    pred_pairs: Sequence[tuple[str, str]],
    gold_pairs: Sequence[tuple[str, str]],
) -> float:
    """Compute F1 score between predicted and golden symmetry pairs."""
    p_set = {frozenset(p) for p in pred_pairs if len(p) == 2}
    g_set = {frozenset(p) for p in gold_pairs if len(p) == 2}
    if not p_set and not g_set:
        return 1.0
    if not p_set or not g_set:
        return 0.0
    tp = len(p_set & g_set)
    prec = tp / len(p_set)
    rec = tp / len(g_set)
    return 0.0 if (prec + rec) == 0.0 else (2.0 * prec * rec) / (prec + rec)


def _discover_split_circuits(golden_dir: Path, split: str, limit: int) -> list[Path]:
    split_dir = golden_dir / split if (golden_dir / split).is_dir() else golden_dir
    files = sorted(split_dir.rglob("*.ckt.json"))
    if limit > 0:
        files = files[:limit]
    return files


def evaluate_corpus(
    golden_dir: Path,
    *,
    split: str = "heldout",
    limit: int = 15,
    disabled_rules: list[str] | None = None,
    filter_by_motifs: bool = False,
    schema_v2: bool = False,
    few_shot_k: int = 0,
    max_repairs: int = 1,
    transport: LlmTransport | None = None,
) -> dict[str, Any]:
    """Run batch evaluation on ``golden_dir/<split>`` and aggregate quantitative metrics."""
    circuits = _discover_split_circuits(golden_dir, split, limit)
    sys_prompt = compile_system_prompt(
        load_semantic_rulebook(),
        disabled_ids=disabled_rules or (),
        include_v2=schema_v2,
    )
    prompt_tokens_est = max(1, len(sys_prompt) // 4)

    pass1 = 0
    pass2 = 0
    taus: list[float] = []
    sym_f1s: list[float] = []
    orient_ok_flags: list[float] = []
    wire_lens: list[float] = []
    wire_bends: list[int] = []
    wire_crossings: list[int] = []
    per_circuit: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="cktir_eval_prompt_") as tmp:
        tmp_dir = Path(tmp)
        for ckt_path in circuits:
            stem = ckt_path.name.removesuffix(".ckt.json")
            out_plan = tmp_dir / f"{stem}.plan.json"
            res = run_plan_verify_repair_loop(
                ckt_path,
                out_plan,
                max_repairs=max_repairs,
                transport=transport,
                disabled_rules=disabled_rules,
                filter_by_motifs=filter_by_motifs,
                schema_v2=schema_v2,
                golden_dir=golden_dir if few_shot_k > 0 else None,
                few_shot_k=few_shot_k,
            )
            passed = res.get("status") == "passed"
            attempts = int(res.get("attempts", 0))
            if passed and attempts == 1:
                pass1 += 1
            if passed:
                pass2 += 1

            rec: dict[str, Any] = {"circuit": stem, "passed": passed, "attempts": attempts}
            if passed and out_plan.is_file():
                design = load_design(ckt_path)
                mod = design.root
                raw_plan = json.loads(out_plan.read_text(encoding="utf-8"))
                parsed = parse_semantic_plan(
                    raw_plan, mod.devices.keys(), valid_instance_refs=mod.instances.keys(), module=mod
                )
                snap, page = run_layer_b_pipeline(mod, semantic_plan=parsed)
                ph, pv = _index_prior_hv(snap.wire_segments)
                ww = _count_perp_crossings(snap.wire_segments, ph, pv)
                outward = audit_mirror_gate_orientation(
                    mod, dict(snap.placed_devs), snap.power_rails, snap.ground_rails, sym_pairs=parsed.symmetry_pairs
                )
                orient_ok = 1.0 if not outward else 0.0
                orient_ok_flags.append(orient_ok)
                wire_lens.append(float(page.metrics.total_wire_length))
                wire_bends.append(int(page.metrics.wire_bends))
                wire_crossings.append(int(ww))
                rec.update(
                    {
                        "score": round(float(page.metrics.layout_score), 1),
                        "wire_length": round(float(page.metrics.total_wire_length), 1),
                        "wire_bends": int(page.metrics.wire_bends),
                        "wire_crossings": int(ww),
                        "outward_mirror_gates": list(outward),
                    }
                )
                gold_plan_path = ckt_path.with_name(f"{stem}.plan.json")
                if gold_plan_path.is_file():
                    gold_raw = json.loads(gold_plan_path.read_text(encoding="utf-8"))
                    gold_cols = {p["ref"]: float(p["col"]) for p in gold_raw.get("placements", []) if "ref" in p and "col" in p}
                    pred_cols = {s.ref: s.col for s in parsed.placements}
                    tau = kendall_tau_col_order(pred_cols, gold_cols)
                    f1 = symmetry_pair_f1(parsed.symmetry_pairs, [tuple(p) for p in gold_raw.get("symmetry_pairs", [])])
                    taus.append(tau)
                    sym_f1s.append(f1)
                    rec["col_order_kendall_tau"] = round(tau, 3)
                    rec["symmetry_pair_f1"] = round(f1, 3)
            per_circuit.append(rec)

    n = max(1, len(circuits))
    return {
        "split": split,
        "circuit_count": len(circuits),
        "schema": "semantic-layout-plan-v2" if schema_v2 else "semantic-layout-plan-v1",
        "disabled_rules": disabled_rules or [],
        "few_shot_k": few_shot_k,
        "prompt_tokens_est": prompt_tokens_est,
        "pass_at_1": round(pass1 / n, 4),
        "pass_at_2": round(pass2 / n, 4),
        "mirror_orientation_agreement": round(sum(orient_ok_flags) / max(1, len(orient_ok_flags)), 4),
        "col_order_kendall_tau": round(sum(taus) / max(1, len(taus)), 4) if taus else None,
        "symmetry_pair_f1": round(sum(sym_f1s) / max(1, len(sym_f1s)), 4) if sym_f1s else None,
        "avg_wire_length": round(sum(wire_lens) / max(1, len(wire_lens)), 1) if wire_lens else 0.0,
        "avg_wire_bends": round(sum(wire_bends) / max(1, len(wire_bends)), 2) if wire_bends else 0.0,
        "avg_wire_crossings": round(sum(wire_crossings) / max(1, len(wire_crossings)), 2) if wire_crossings else 0.0,
        "circuits": per_circuit,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate semantic layout prompt rules on external Golden corpus.")
    parser.add_argument("--golden-dir", type=Path, required=True, help="Path to external cktir-golden-schematics directory.")
    parser.add_argument("--split", choices=["cal", "heldout"], default="heldout", help="Corpus split to evaluate.")
    parser.add_argument("--limit", type=int, default=15, help="Maximum circuits to evaluate (0 = all).")
    parser.add_argument("--disable-rules", default="", help="Comma-separated rule IDs to ablate.")
    parser.add_argument("--filter-by-motifs", action="store_true", help="Filter non-global rules by detected motifs.")
    parser.add_argument("--schema-v2", action="store_true", help="Evaluate semantic-layout-plan-v2 prompt.")
    parser.add_argument("--few-shot-k", type=int, default=0, help="Number of cal few-shot examples to inject.")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Optional JSON report output path.")
    args = parser.parse_args(argv)

    disabled = [r.strip() for r in args.disable_rules.split(",") if r.strip()]
    report = evaluate_corpus(
        args.golden_dir,
        split=args.split,
        limit=args.limit,
        disabled_rules=disabled,
        filter_by_motifs=args.filter_by_motifs,
        schema_v2=args.schema_v2,
        few_shot_k=args.few_shot_k,
    )
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
