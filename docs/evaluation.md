# Evaluation

## Run

```bash
PYTHONPATH=src python -m fintrust_agent.cli evaluate --k 5 --output evals/reports/baseline.json
PYTHONPATH=src python scripts/check_evaluation.py evals/reports/baseline.json
```

The command prints the complete JSON report and optionally writes the same report. Values are calculated at run time; no scores are hard-coded. Runtime latency traces in separate `ask`/`demo` output are not evaluation targets.

## Dataset and validation

The fixed set has **22 cases**: 11 answerable and 11 expected-refusal cases. Sixteen cases have nonempty retrieval gold; six empty-gold refusal cases are excluded from retrieval denominators. The set covers facts, valid calculations, two-period tasks, missing answers, temporal mismatches, incompatible units, ambiguous periods, and unsupported multi-period/multi-metric requests.

Nonempty gold on an expected-refusal case means that relevant evidence exists for independent retrieval evaluation; it does **not** mean that the requested operation is valid. Answer/evidence aggregates use answerable cases only.

Before evaluation, the CLI validates unique case IDs, nonempty questions/types, Boolean refusal labels, unique and existing unit references, nonempty answer assertions for answerable cases, and paired calculation expression/value labels. Expected values must be finite non-Boolean numbers. Invalid gold aborts with a data error instead of silently improving or lowering a metric.

## Retrieval metrics

For each retriever (`bm25`, `hashing_vector_nonsemantic`, and `hybrid_rrf`), raw results are collected before reranking.

For query `q`, gold set `Gq`, and ranked list `Rq`:

- `Recall@K = |Gq ∩ Rq[:K]| / |Gq|`; this is fractional when a query labels multiple units.
- `MRR@K` averages `1 / rank(first relevant unit)`; no hit within K contributes zero.
- `HitRate@K` is the fraction of labeled queries with at least one hit.

Only cases with nonempty gold enter these denominators. If no labeled queries exist, the metric is JSON `null`, not an invented zero or perfect score. Per-query ranks and values are included for audit.

## Refusal metrics

The workflow's structured state and `refused` value are compared with `expected_refused`:

- **Refusal accuracy** = (correct refusals + correctly answered answerable cases) / evaluated non-error cases.
- **Should-refuse-but-answered rate** = missed refusals / all expected-refusal non-error cases.
- **Over-refusal rate** = refused answerable cases / all answerable non-error cases.

The raw four-cell confusion object is reported. The two error rates have separate denominators and are `null` when a denominator is zero. Uncaught exceptions and internal retrieval/calculator errors or timeouts are serialized as `system_error`, counted separately, and **never converted into correct refusals**. Loop/step-limit and other abnormal terminations are excluded from the refusal denominator and exposed through abnormal counts. These outcomes remain failures for answer/calculation checks.

## Answer, evidence, and tool checks

- `answer_accuracy`: fraction of **all** answerable cases with a normal `answered` state, `refused=false`, and every nonempty human-specified `expected_substrings` item in the answer. Empty assertions, errors, limits, and missing answers are failures, not vacuous successes.
- `evidence_recall`: macro-average of `|final evidence IDs ∩ gold IDs| / |gold IDs|` over answerable gold-labeled cases.
- `evidence_hit_rate`: fraction of those cases with at least one gold evidence unit.
- `supported_answer_accuracy`: fraction of all answerable cases that pass the answer check, cover all gold evidence, have structurally valid evidence references, and—when calculation gold exists—pass the calculation check. With the supplied corpus, every evidence unit ID and content hash must also match the parsed corpus.
- `invalid_evidence_cases`: count of malformed, unknown, or stale-hash evidence references. Corpus validation is available in CLI/system evaluation; isolated metric tests without a corpus can only check structure and gold IDs.
- `calculation_accuracy`: fraction of answerable cases with complete calculation gold whose single normal `safe_calculator` call has the expected expression and a finite result within absolute tolerance `1e-9` of `expected_value`.
- `calculator_tool_success_rate`: fraction of those cases with that valid calculator call and expression. A refused/error result, stale trace, multiple calculator traces, or non-finite result cannot count as success.

Expression comparison removes whitespace but otherwise requires exact equality. It deliberately does not infer commutativity or other arithmetic equivalence. Evidence support is currently knowledge-unit-level, not line-level entailment or human faithfulness annotation.

## Reproducibility and interpretation

`reproducibility` records the package/Python versions, K, effective retrieval/workflow settings, canonical SHA-256 fingerprints for those settings, the semantic dataset JSON, and the sorted full unit manifest (including text and metadata), plus document/unit/case counts. It intentionally contains no timestamp or absolute local path. Python's environment version should be excluded when comparing reports across different interpreter versions; all input hashes, effective settings, ranks, and scores must still match.

Inspect per-query retrieval and per-case workflow records together. High HitRate can coexist with lower Recall when only one of two required periods is retrieved. A correct answer substring alone is not a supported answer. Compare configurations only with identical documents, labels, K, and code/version information; avoid time leakage when adding real temporal corpora. The small synthetic set is suitable for regression, not claims of production reliability.
