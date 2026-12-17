# Semantic readability and plan integrity

**Status** Proposed follow-up to v0.25.0, baseline [0821915](https://github.com/why250/cktir-flow/commit/08219150f761352b5b3897848c268d783fc1c6fe). No release number reserved.

The [v0.25 plan](v025-semantic-milp-unification-and-anti-patch-plan.md) introduced semantic MILP refinement and additional circuit audits. This plan supplies regression cases and coverage signals for the [Golden improvement loop](autonomous-golden-improvement-loop-plan.md). Keep placement policy in Flow, preserve host API v2 and keep electrical and geometry gates independent.

## PR 1 · P0 · Detect inverted differential tails

The following experiment ran on v0.24.0 (`fde62d0`). Source review at the baseline above confirms that [audit_dc_flow_monotonicity](../src/cktir_flow/layer_d/semantic_audit.py) still starts from an ideal high-side source or a PMOS. Re-run the example before making changes, since refinement can move symbols.

Use [five_t_ota_module](../tests/conftest.py) with schema `semantic-layout-plan-v1`. Pass the following placements to `run_layer_b_pipeline` with `strict_semantic_plan=True`. Change only M5.

| Ref | Column | Control tier | Inverted tier |
| --- | ---: | ---: | ---: |
| M1 | 0 | 1 | 1 |
| M2 | 2 | 1 | 1 |
| M3 | 0 | 0 | 0 |
| M4 | 2 | 0 | 0 |
| M5 | 1 | 2 | -1 |

Both originally cleared geometry and returned empty DC findings. The inverted tail appeared above both loads. Treat this as a drawing convention, never as evidence of electrical malfunction.

- [ ] Start with a unit test using fixed symbol centers. Identify two same-polarity input devices with distinct gates sharing a non-rail source net driven by a matching tail drain. Require the tail source on the expected rail. Ignore bulk and gate-only connections when constructing conduction edges.
- [ ] For NMOS, expect the tail below both inputs. Reverse the ordering for PMOS. Use the existing Y tolerance, stable pair ordering and deduplication. Preserve ideal-source checks.
- [ ] Test the control, inversion, mirrored PMOS case, renamed refs, shuffled payload, and ambiguous switched or dynamic cases. Avoid hard failures on ambiguous paths. Never branch on fixture IDs or device counts.
- [ ] With refinement both enabled and disabled, inspect final symbol centers. A remaining inversion must raise `semantic_readability_failed` with the affected pairs. A corrected layout must pass. Keep the control clean and verify refinement cannot introduce a new inversion.

Extend to cascodes, folded paths and bipolar stages only after separate positive and negative controls establish the direction of each motif.

## PR 2 · P1 · Preserve intent through parsing and placement

Use the mixed R1 / XBUF / C1 fixture in [the hierarchy tests](../tests/test_v023_sidecar_llm_and_hierarchy.py). On v0.24 toggling only `inst:XBUF.flip_x` produced identical strict SVGs. The current [instance renderer call](../src/cktir_flow/layer_b/p4_semantic.py) still omits orientation flags.

- [ ] In strict mode reject unsupported true instance flags (`flip_x`, `horizontal`) with a structured reason, qualified ref, field and repair hint before placement. Keep absent and false defaults compatible. If implementing mirroring instead, verify port sides and net bindings as well as visual changes. Document non-strict behavior in the [prompt guide](semantic-layout-plan-prompt.md).
- [ ] Reproduce identity loss in [parse_semantic_plan](../src/cktir_flow/layer_b/semantic_plan.py) with device A at (0,0), instance inst:A at (3,1) and symmetry pair ["A","inst:A"]. The parser discards the instance discriminator before comparing names. Preserve typed keys through deduplication, column lookup and snapshot conversion. Reject unsupported mixed pairs explicitly.
- [ ] Test raw JSON and parsed-plan round trips, reversed pair order and distinct columns. No accepted constraint may disappear silently. Exercise the CLI and mocked repair path with a corrected second submission.

## PR 3 · P1 · Make audit coverage visible

The [strict pipeline](../src/cktir_flow/layer_b/__init__.py) skips the readability call whenever the module has instances. Removing that guard alone could produce false positives across opaque boundaries.

- [ ] Evaluate complete local motifs in mixed modules. Treat unknown paths through instance ports as unresolved. Add block-level signal ordering only where port direction and stage relationships are known.
- [ ] Report per-rule status, evaluated count, skipped count and reason. Use `passed` for evaluated clean cases, `failed` for confirmed violations, `not_applicable` for absent motifs and `skipped` for insufficient evidence. Preserve current error reasons and expose coverage additively. Do not reward zero evaluated cases.
- [ ] Add an unrelated block to the inverted OTA and retain the failure. Verify the clean mixed control and a SAR hierarchy with opaque blocks. Assert coverage and unchanged routing gates in each case.

## Evaluation and merge criteria

Land each implementation independently with a failing regression first. Run the following from the repository root with the host benchmarks and EDA plugin installed.

```sh
ruff check src tests
python -m pytest -q -rs
CKTIR_REQUIRE_FLOW_BRIDGES=1 python -m pytest -q ../cktir/tests/test_flow_bridge_integration.py
```

Retain the existing CI benchmark and SAR12 checks. Report external fixture skips separately. For the Golden loop, compare human, deterministic and guided drawings on the same circuits. Publish detected inversions, false alarms on clean controls, evaluated versus eligible motifs, and repair success within a fixed attempt budget. Require all seeded unambiguous inversions detected and zero new control failures before promoting each rule. Keep symmetry, functional grouping and bias separation advisory until blind reviewer comparisons support a threshold. Use held-out designs only for evaluation.
