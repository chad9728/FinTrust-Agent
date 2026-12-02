<div align="center">
  <img src="docs/assets/fintrust-banner.svg" alt="FinTrust-Agent: evidence-grounded financial document QA" width="100%">

  <p>
    <a href="https://github.com/chad9728/FinTrust-Agent/actions/workflows/ci.yml"><img src="https://github.com/chad9728/FinTrust-Agent/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
    <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10%2B-177245?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+"></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-0f766e?style=flat-square" alt="MIT license"></a>
    <img src="https://img.shields.io/badge/Runtime-standard_library-334155?style=flat-square" alt="Standard library only">
  </p>

  <p><strong>English</strong> · <a href="README.zh-CN.md"><strong>简体中文</strong></a></p>
  <p>
    <a href="#see-it-in-action">Demo</a> ·
    <a href="#quick-start">Quick start</a> ·
    <a href="#architecture">Architecture</a> ·
    <a href="docs/self-review.md">Self-review</a> ·
    <a href="evals/reports/baseline.json">Evaluation report</a>
  </p>
</div>

FinTrust-Agent is a runnable, open-source **MVP reference implementation** for reliable financial-document question answering. It emphasizes inspectable evidence, deterministic tools, explicit refusal, and reproducible regression metrics rather than a chat UI.

> **Offline and non-generative:** this repository does not call an LLM. Answers are extractive/template-based. Its `HashingEmbedder` is **offline lexical feature hashing, not a semantic vector model**. All bundled entities and figures are entirely fictional. Nothing here is investment advice or a real financial disclosure.

## 中文速览

**[打开完整中文版 →](README.zh-CN.md)**

这是一个面向金融文档的可靠问答 MVP，重点不是“聊起来像一个模型”，而是让每个结果都能被检查：

| 能力 | 当前实现 |
|---|---|
| 证据追溯 | 文档、版本、章节、页码、锚点和内容哈希 |
| 安全计算 | 标签表格行、两个操作数、安全 AST 和完整工具轨迹 |
| 明确拒答 | 证据不足、年份不符、单位冲突、操作数歧义均不强行回答 |
| 回归评测 | 22 条合成样例，检查检索、答案、证据、计算与拒答 |

## Features

- Python 3.10+; **zero runtime dependencies outside the standard library**.
- Heading-aware Markdown units with document version, section path, page, anchor, text hash, report period, effective date, source URI, and license.
- Chinese/English lexical tokenization, BM25, stable non-semantic hashing vectors, Reciprocal Rank Fusion (RRF), and a pluggable reranker interface.
- A closed-schema AST calculator for finite numeric `+`, `-`, `*`, `/`, parentheses, and unary signs. It never calls Python `eval`.
- A finite workflow with routing, retrieval, evidence gates, refusal, two-operand calculations, two-period retrieval, retries, loop detection, timeouts, and structured tool traces.
- Twenty-two annotated synthetic questions: 11 answerable and 11 expected refusals, including temporal, unit-conflict, ambiguity, and unsupported multi-item boundaries.
- Runtime-computed retrieval, refusal, answer, final-evidence, supported-answer, exact calculation-expression, and reproducibility metrics in JSON.

## See it in action

These are actual outputs from the bundled synthetic regression set, not fabricated product screenshots.

| Question | Structured result | Evidence / guard |
|---|---|---|
| 北辰银行2024年的营业收入是多少？ | `营业收入：126.0 亿元` | `beichen-bank-2024#2024-年度主要指标` |
| 比较2023年和2024年北辰银行净利润，并计算增长额。 | `38.4 - 32.0 = 6.4 亿元` | Separate period retrieval + exact calculator trace |
| 明远资产2025年的生效日期是什么？ | **Refused** · `effective_date_year_mismatch` | Does not reuse the 2024 date or invent evidence |

Run `PYTHONPATH=src python -m fintrust_agent.cli demo` locally, or inspect the [structured demo output](evals/reports/demo.json).

## Quick start

No dependency installation is needed. From the repository root:

```bash
PYTHONPATH=src python -m fintrust_agent.cli demo
PYTHONPATH=src python -m fintrust_agent.cli ask "北辰银行2024年的营业收入是多少？"
PYTHONPATH=src python -m fintrust_agent.cli evaluate --k 5 --output evals/reports/baseline.json
PYTHONPATH=src python scripts/check_evaluation.py evals/reports/baseline.json
```

Run all tests:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

The explicit `PYTHONPATH=src` keeps test discovery independent of test-module import order. An optional editable install exposes `fintrust-agent`, but installation is not required. Demo/evaluation resources currently use the source-tree layout; running an installed command from another working directory or building a self-contained wheel is not yet supported.

## Architecture

```mermaid
flowchart LR
    A["Markdown + metadata"] --> B["Heading-aware units<br/>provenance + SHA-256"]
    B --> C["BM25"]
    B --> D["Hashing vectors<br/>non-semantic"]
    C --> E["RRF fusion"]
    D --> E
    E --> F["Lexical coverage reranker"]
    F --> G{"Task route"}
    G -->|Fact| H{"Positive evidence?"}
    H -->|Yes| I["Answer + citations"]
    H -->|No| J["Explicit refusal + reason"]
    G -->|Calculation| K["Two labeled operands"]
    K -->|Valid units and values| L["Safe AST calculator"]
    L --> I
    K -->|Missing or ambiguous| J
    G -->|Limits or tool errors| M["Structured limit / system error"]
```

RRF combines rank positions, not incompatible BM25 and cosine score scales. See [architecture](docs/architecture.md), [data card](docs/data-card.md), and [evaluation definitions](docs/evaluation.md).

## Regression snapshot

Current results on the **small synthetic regression set**:

| Check | Result |
|---|---:|
| Answerable / expected-refusal cases | 11 / 11 |
| Hybrid Recall@5 / MRR@5 | 1.0 / 0.90625 |
| Answer checks / supported answers | 11/11 / 11/11 |
| Valid calculations | 5/5 |
| Correct refusals | 11/11 |
| System errors / invalid evidence | 0 / 0 |

These numbers are regression evidence only—not real-world financial accuracy, statistical generalization, or production readiness. Reproduce them with the commands above and inspect [baseline.json](evals/reports/baseline.json).

## Repository map

- `src/fintrust_agent/ingestion/`: Markdown structure and metadata.
- `src/fintrust_agent/retrieval/`: BM25, non-semantic hashing vectors, RRF, reranking.
- `src/fintrust_agent/tools/`: validated calculator.
- `src/fintrust_agent/workflows/`: deterministic extractive QA state machine.
- `src/fintrust_agent/evaluation/`: metric implementations.
- `examples/documents/`: three completely fictional Markdown documents.
- `evals/data/questions.json`: 22 evaluation cases with checked unit references.
- `docs/self-review.md`: reproduced defects, fixes, and remaining limitations.
- `configs/default.json`: retrieval and workflow limits.

## MVP limitations

- Only UTF-8 Markdown and a deliberately flat metadata subset are supported; no PDF/OCR/table reconstruction.
- Hashing vectors encode lexical overlap only. They do not understand synonyms, semantics, or financial concepts.
- The workflow recognizes a narrow set of Chinese/English calculation patterns and labeled three-column Markdown rows. It is not a general agent or natural-language reasoning system.
- Retrieval and evidence coverage thresholds are heuristics; false retrieval, over-refusal, and missed refusal remain possible.
- Evidence support is knowledge-unit-level, not line-level semantic entailment or human faithfulness review.
- No real-time data, trading, investment recommendations, LLM generation, or complex multi-agent behavior.

See [limitations](docs/limitations.md) before extending or evaluating the project. The latest defect reproductions and fixes are recorded in [self-review](docs/self-review.md).

## Roadmap

1. Add independently reviewed synthetic or properly licensed documents and adversarial cases.
2. Add retrieval/reranker ablations with latency distributions and versioned regression comparisons.
3. Add line-level citation annotations, unit conversion/dimensional checks, and human faithfulness review.
4. Add optional model adapters behind interfaces while retaining offline deterministic baselines.
5. `FinTrust-Agent` remains a working name; complete final naming, similar-project, and trademark checks before formal portfolio promotion.

## Contributing and license

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Code is MIT licensed; synthetic example documents declare CC0-1.0 in their own metadata. See [LICENSE](LICENSE).
