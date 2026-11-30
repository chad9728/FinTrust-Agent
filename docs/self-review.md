# MVP self-review and regression fixes

## Method

Two independent read-only reviews covered the core workflow and evaluation/release contracts. Every high-priority finding was reproduced against the previous implementation, converted into a failing automated test where applicable, and then rechecked against the existing suites. The review did not treat intentionally unsupported PDF, LLM, OCR, or open-ended Agent behavior as a defect.

## Confirmed defects and fixes

| Area | Reproduced defect | Correction |
|---|---|---|
| Temporal grounding | Asking for a 2025 effective date returned the document's 2024-03-01 date. | An explicit requested year must match the effective-date year; otherwise return `effective_date_year_mismatch`. |
| Unit consistency | Revenue in 亿元 could be subtracted from an NPL ratio in %, with the unit silently removed. | Calculations require compatible equal unit labels. Mixed units return `incompatible_units` before the calculator is called. |
| Operand ambiguity | When two companies supplied conflicting values and the question named no company, one value was selected arbitrarily. | Select only among best lexical matches; equally relevant conflicting values return `ambiguous_operand`. |
| Period truncation | A three-period sum silently used `years[:2]`, ignoring the third requested period. | Only the supported two-period template is accepted; larger requests return `too_many_periods`. |
| Operand truncation | A three-metric sum silently used `labels[:2]`. | Exactly two operands are required; larger requests return `unsupported_operand_count`. |
| Incomplete answers | Requests for two periods or two metrics “分别” returned only one value. | Unsupported multi-period/multi-metric fact templates now refuse instead of presenting a partial answer as complete. |
| Missing period | A no-year profit question could select either the current or comparative row. | Conflicting values across several periods return `ambiguous_report_period`. |
| Tool boundary | A calculator `RuntimeError` escaped instead of producing a structured result. | Tool-call exceptions and non-finite results become `system_error`; they are not normal refusals. |
| Answer metric | Empty assertions or `system_error` output could produce `answer_correct=true`. | Correctness requires an answered state, `refused=false`, and nonempty human assertions. Errors remain in the answerable denominator as failures. |
| Evidence metric | A correct answer string could be paired with wrong or fabricated evidence without affecting the score. | Added final evidence recall/hit and supported-answer checks; known corpora also validate evidence IDs and content hashes. |
| Calculation metric | The previous check ignored `expected_expression`, so an unrelated expression with the same result could pass. | A single successful calculator call must match the expected expression after whitespace normalization and return a finite value within absolute tolerance `1e-9`. |
| Configuration | Infinite/NaN parameters and all-zero active RRF weights were accepted. | Added finite-number validation and a positive-active-weight requirement. |
| Reproducibility | Reports omitted input/configuration fingerprints. | Reports include dataset, effective configuration, and full corpus-manifest hashes plus runtime/package versions and cardinalities. |
| CI gate | CI previously checked only that evaluation output was valid JSON. | A standard-library checker now asserts report integrity and can compare a regenerated report with the checked-in baseline. |

The new adversarial cases are also persisted in `evals/data/questions.json`; they are not only one-off review commands.

## Verification

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m fintrust_agent.cli evaluate --k 5 --output evals/reports/baseline.json
PYTHONPATH=src python scripts/check_evaluation.py evals/reports/baseline.json
```

See `evals/reports/baseline.json` for the regenerated counts and metrics. The enlarged synthetic set changes retrieval averages; old scores are not carried forward.

## Remaining limitations

- Operand disambiguation and evidence coverage are lexical heuristics, not semantic or causal verification.
- Evidence support is evaluated at labeled knowledge-unit level. It is not yet line-level entailment, human faithfulness annotation, or proof that a metric definition is financially appropriate.
- Equal unit labels are only a conservative compatibility check; unit conversion and dimensional analysis are not implemented.
- Tool timeouts are detected after the call returns, not by preemptively killing a blocked process.
- Twenty-two synthetic cases remain a small regression set, not a benchmark of real financial performance.
- The local repository has not been committed or pushed; source revision/tag based release provenance must be added when a public Git history is created.
