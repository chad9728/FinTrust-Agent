# Architecture

## Design goals

The MVP optimizes for inspectability and bounded failure, not open-ended autonomy. Every successful response must come from retrieved text or a safe calculation over extracted values. There is no hidden generative model.

## Components

### Ingestion

`ingestion/markdown.py` parses a strict flat front-matter subset and optional companion JSON. Each heading starts a new knowledge unit containing only its direct body; nested headings create their own units. `section_path` retains all ancestor headings. Fenced code blocks are not interpreted as headings. `<!-- page: N -->` before a heading records its starting page; otherwise `page` may be null and `anchor` remains available.

`content_hash` is SHA-256 over the unit's NFKC-normalized, newline-normalized, stripped **text only**. It is not a hash of source metadata. Unit IDs are `doc_id#anchor`, with deterministic suffixes for repeated anchors.

### Retrieval

- `tokenizer.py`: NFKC/case normalization, English/number tokens, and CJK unigrams/bigrams.
- `BM25Retriever`: conventional BM25 with nonnegative IDF, positive-score filtering, and `unit_id` tie-breaking.
- `HashingEmbedder`: stable BLAKE2b signed feature hashing and L2 normalization. It is **offline lexical feature extraction, non-semantic, and not a neural embedding model**.
- `VectorRetriever`: cosine similarity over those lexical features, with an original-token-overlap filter that prevents wholly OOV queries from matching only through hash collisions.
- `HybridRetriever`: candidate retrieval followed by Reciprocal Rank Fusion, `weight / (rrf_k + rank)`, with ranks starting at one. Raw scores never enter the fusion formula.
- `Reranker`: abstract interface. `CoverageReranker` adds a transparent distinct-query-token coverage score.

### Tools

`CalculatorTool` accepts exactly `{"expression": "..."}`. The calculator whitelists characters, length, AST nodes, and depth; only finite numeric constants, four binary operators, parentheses, and unary signs are accepted. Names, calls, attributes, exponentiation, Boolean values, division by zero, and non-finite results are rejected.

### Workflow

The workflow is a bounded state machine:

1. Route to `fact`, `calculation`, or `multi_step` using transparent lexical rules.
2. Retrieve and rerank. A requested year must occur in the current non-root heading/body for facts, and in the current non-root heading for numeric rows. This avoids treating document-level comparative metadata as the current section's period.
3. Facts require lexical coverage and a positive candidate line. Lines saying that information is absent do not become positive answers.
4. Calculations support exactly two labeled operands whose metric labels occur literally in the question. Two-period tasks perform separate bounded retrievals and check metric consistency. Competing values are selected by best lexical relevance; equally relevant conflicting values and incompatible units are refused.
5. Only validated operand expressions reach the calculator. Requests for more than two periods or operands are refused rather than silently truncated.
6. Missing evidence and unsupported operations produce structured refusals. Tool timeouts/errors are `system_error` with `refused=null`; step/loop limits are `limit_exceeded`, so neither is counted as a valid refusal.

Every tool call has `step`, `tool`, `arguments`, `status`, `error`, and usually `result`/`latency_seconds`. Repeated identical tool arguments trigger `loop_detected`. `max_steps`, `max_retries`, and `tool_timeout_seconds` bound execution. Refusal is represented by the structured Boolean `refused` and `reason`, never inferred from answer wording. Retrieval/calculator exceptions and timeouts set top-level `status` and `termination` to `system_error`, with `refused: null`; loop/step limits use `status: limit_exceeded`. These abnormal outcomes are not normal evidence-based refusals.

## Output contract

```json
{
  "status": "answered",
  "answer": "extractive/template answer or explicit refusal",
  "evidence": [{"unit_id": "...", "content_hash": "...", "text": "..."}],
  "refused": false,
  "reason": null,
  "route": "fact",
  "mode": "offline-extractive-template-no-llm",
  "tool_traces": [],
  "steps": 1,
  "termination": "answered"
}
```

Evidence includes all provenance fields and inspectable retrieval components. Runtime latencies are informational and are not expected to be byte-identical across runs; rankings, answers, arguments, and evidence are deterministic.

## Extension points

Implement `Reranker`, provide another retriever with `search(query, top_k)`, or replace the workflow explicitly. New model/network adapters should remain optional and must not weaken provenance, validation, bounded execution, or evaluation contracts.
