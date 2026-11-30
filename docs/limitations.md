# Limitations and safety boundaries

## Not semantic retrieval

`HashingEmbedder` hashes lexical tokens into a fixed vector and uses cosine similarity. It has no learned parameters and no semantic representation. Similar-looking token overlap can be irrelevant; semantically equivalent wording with different tokens can be missed. RRF and coverage reranking remain lexical heuristics.

## Not an LLM or general agent

The workflow does not generate free-form language. It extracts lines and fills templates. Routing, operation detection, period handling, and operand extraction cover only documented patterns. Unsupported operations should be refused, but heuristic errors are still possible. It does not plan arbitrary tool chains, reason over unstructured financial tables, or verify real-world accounting logic.

## Narrow parsing

Only UTF-8 Markdown and flat metadata are supported. Tables are line-oriented; merged cells, HTML tables, nested metadata, PDF/OCR, footnotes, units outside the expected column, and complex period structures are unsupported. A single unit stores only a starting page. Hashing detects text change, not source authenticity or semantic equivalence.

## Temporal and evidence heuristics

The requested-year gate reduces comparative-period mixups but is not a temporal knowledge model. Document-level period strings can mention multiple years. Evidence coverage can over-refuse valid paraphrases or accept misleading overlap. Negative/disclosure statements are filtered with a finite phrase list and should not be treated as exhaustive compliance logic.

## Calculation scope

The calculator safely evaluates arithmetic syntax. The workflow rejects equally relevant conflicting operands and unequal unit labels, but these are conservative lexical checks rather than semantic entity resolution, unit conversion, or dimensional analysis. It supports exactly two operands in a small set of sum/difference/growth-amount tasks, not general financial models. Percentage-point formatting is a template convention, not an accounting validation layer.

## Evaluation scope

Twenty-two synthetic cases and three fictional documents can catch regressions but cannot establish generalization, statistical significance, production readiness, or investment usefulness. Answer substring and knowledge-unit evidence checks are not human line-level faithfulness judgments. Raw retrieval metrics and final workflow metrics measure different stages and must not be conflated. Reusing the corpus for indexing and evaluation is intentional for this component test, not a benchmark split.

## Operational boundaries

No network retrieval, real-time quotes, trading, recommendations, authentication, persistent secrets, or personally identifiable data handling is provided. Tool timeouts are checked around synchronous local calls and are not hard preemption of malicious native code. Standard-library-only code reduces dependency risk but does not eliminate application security risks.

Before production use, add independent data/label review, real document/time splits, adversarial safety testing, access controls, monitoring, and expert financial/compliance review. Before public release, perform final project-name, similar-project, and trademark checks.
