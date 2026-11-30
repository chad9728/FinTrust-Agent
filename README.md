# FinTrust-Agent

FinTrust-Agent is a runnable, open-source **MVP reference implementation** for reliable financial-document question answering. It emphasizes inspectable evidence, deterministic tools, explicit refusal, and reproducible regression metrics rather than a chat UI.

> **Offline and non-generative:** this repository does not call an LLM. Answers are extractive/template-based. Its `HashingEmbedder` is **offline lexical feature hashing, not a semantic vector model**. All bundled entities and figures are entirely fictional. Nothing here is investment advice or a real financial disclosure.

## Features

- Python 3.10+; **zero runtime dependencies outside the standard library**.
- Heading-aware Markdown units with `doc_id`, `document_version`, `section_path`, `page`, `anchor`, `text`, `content_hash`, `report_period`, `effective_date`, `source_uri`, and `license`.
- Flat front-matter subset or companion JSON metadata with explicit precedence.
- Chinese/English lexical tokenization, BM25, stable non-semantic hashing vectors, Reciprocal Rank Fusion (RRF), and a pluggable reranker interface.
- A closed-schema AST calculator for finite numeric `+`, `-`, `*`, `/`, parentheses, and unary signs. It never calls Python `eval`.
- A finite workflow with routing, retrieval, evidence gates, refusal, simple calculations, multi-period retrieval, retries, loop detection, timeouts, and structured tool traces.
- Twenty-two annotated synthetic questions (11 answerable, 11 expected refusals), including temporal, unit-conflict, ambiguity, and unsupported multi-item boundaries.
- Runtime-computed Recall@K, MRR, refusal metrics, answer checks, final-evidence recall/hit rate, supported-answer accuracy, exact calculation-expression checks, and reproducibility hashes in JSON.

## Quick start

No dependency installation is needed. From this directory:

```bash
PYTHONPATH=src python -m fintrust_agent.cli demo
PYTHONPATH=src python -m fintrust_agent.cli ask "北辰银行2024年的营业收入是多少？"
PYTHONPATH=src python -m fintrust_agent.cli evaluate --k 5 --output evals/reports/baseline.json
PYTHONPATH=src python scripts/check_evaluation.py evals/reports/baseline.json
```

`demo` runs a fact, two calculations (including a two-period task), and a question that must be refused. `ask` prints one structured result containing `answer`, `evidence`, `refused`, `reason`, `route`, `steps`, `termination`, and `tool_traces`.

Run all tests against the current sources:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

The explicit `PYTHONPATH=src` keeps test discovery independent of test-module import order; `tests/support.py` also provides path assistance for tests that use it. An optional editable install exposes `fintrust-agent`, but installation is not required. The default demo/evaluate resources currently use the source-tree layout; running an installed command from another working directory or building a self-contained wheel is not yet supported:

```bash
fintrust-agent demo
fintrust-agent ask "北辰银行2024年的营业收入是多少？"
fintrust-agent evaluate --k 5
```

## Architecture

```text
Markdown + metadata
        ↓
heading-aware knowledge units + provenance + SHA-256 text hash
        ↓
BM25 ───────────────┐
                    ├─ RRF → lexical coverage reranker
hashing vectors ────┘         ↓
(non-semantic)       finite offline workflow
                     ├─ fact → positive evidence gate → extract/template
                     ├─ calculation → labeled rows → safe AST calculator
                     └─ multi-period → bounded retrieval per period → calculator
                                      ↓
                       answer + evidence / explicit refusal + traces
```

RRF combines rank positions, not incompatible BM25 and cosine score scales. See [docs/architecture.md](docs/architecture.md), [docs/data-card.md](docs/data-card.md), and [docs/evaluation.md](docs/evaluation.md).

## Repository map

- `src/fintrust_agent/ingestion/`: Markdown structure and metadata.
- `src/fintrust_agent/retrieval/`: BM25, non-semantic hashing vectors, RRF, reranking.
- `src/fintrust_agent/tools/`: validated calculator.
- `src/fintrust_agent/workflows/`: deterministic extractive QA state machine.
- `src/fintrust_agent/evaluation/`: metric implementations.
- `examples/documents/`: three completely fictional Markdown documents.
- `evals/data/questions.json`: 22 evaluation cases with checked unit references.
- `configs/default.json`: all retrieval and workflow limits.

## MVP limitations

- Only UTF-8 Markdown and a deliberately flat metadata subset are supported; no PDF/OCR/table reconstruction.
- Hashing vectors encode lexical overlap only. They do not understand synonyms, semantics, or financial concepts.
- The workflow recognizes a narrow set of Chinese/English calculation patterns and labeled three-column Markdown rows. It is not a general agent or natural-language reasoning system.
- Retrieval and evidence coverage thresholds are heuristics; false retrieval, over-refusal, and missed refusal remain possible.
- Twenty-two synthetic examples are a smoke/regression set, not evidence of production performance or real-world financial accuracy.
- No real-time data, trading, investment recommendations, LLM generation, or complex multi-agent behavior.

See [docs/limitations.md](docs/limitations.md) before extending or evaluating the project. The latest defect reproductions and fixes are recorded in [docs/self-review.md](docs/self-review.md).

## Roadmap

1. Add more independently reviewed synthetic or properly licensed documents and adversarial temporal/unanswerable cases.
2. Add retrieval/reranker ablations with latency distributions and versioned regression comparisons.
3. Add line-level citation annotations, unit conversion/dimensional checks, and human faithfulness review beyond the current unit-level evidence checks.
4. Add optional model adapters behind interfaces while retaining offline deterministic baselines.
5. **Before a public release, complete final naming, similar-project, and trademark checks.** `FinTrust-Agent` is a working name; no GitHub owner, repository URL, or badge is assumed.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Code is MIT licensed; synthetic example documents declare CC0-1.0 in their own metadata. See [LICENSE](LICENSE).
