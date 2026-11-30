# Data card

## Scope and provenance

The corpus consists of three hand-authored, completely fictional UTF-8 Markdown documents:

- `beichen-bank-2024.md`: fictional Beichen Bank financial/risk/liquidity values with 2023 comparatives.
- `yunshan-insurance-2024.md`: fictional Yunshan Insurance operating and solvency values.
- `mingyuan-valuation-policy.md`: a fictional Mingyuan Asset valuation-policy excerpt.

These names do not refer to real entities. No real company filing, private document, market feed, or personal data was used. Synthetic documents declare `source_uri` under `synthetic://fintrust-agent/` and `CC0-1.0`; project code uses MIT. The examples must not be represented as genuine disclosures or used for financial decisions.

## Knowledge-unit schema

| Field | Meaning |
|---|---|
| `unit_id` | Deterministic `doc_id#anchor` identifier |
| `doc_id` | Document-level stable identifier |
| `document_version` | Source version label, not assumed chronological by itself |
| `section_path` | Ordered ancestor/current heading titles |
| `page` | Optional positive starting page from metadata/directive |
| `anchor` | Deterministic normalized heading anchor |
| `text` | Direct section body, excluding front matter/page directives |
| `content_hash` | `sha256:` plus SHA-256 of normalized text |
| `report_period` | Optional document-level period string; comparatives may be described explicitly |
| `effective_date` | Optional validated ISO `YYYY-MM-DD` date |
| `source_uri` | Required provenance URI |
| `license` | Required license identifier |

## Metadata contract

Required string fields: `doc_id`, `document_version`, `source_uri`, `license`. Optional fields: `report_period`, `effective_date`, `page`. Unknown fields and duplicate keys are errors.

Front matter is a **small flat `key: value` subset**, not general YAML. It starts at the first line with `---` and ends at another `---`; nested mappings/lists are not supported. Double-quoted values use JSON string decoding. A companion file for `name.md` is `name.metadata.json` and must contain one JSON object. Precedence is:

```text
explicit parse metadata > companion JSON > front matter
```

`effective_date` must be a real ISO calendar date. `report_period` is intentionally a string rather than an inferred interval; consumers must not assume that comparative years in metadata belong to every section.

## Chunking and hashing

Each heading's direct content becomes one unit. Heading ancestors are stored in `section_path` and included in the retrieval text, but are not silently inserted into quoted evidence. Empty sections are skipped. Fenced code is retained as text. Page directives are recommended immediately before headings because one unit records one starting page.

The hash input contract is exactly:

```text
NFKC(text after CRLF/CR → LF), then strip surrounding whitespace; encode UTF-8; SHA-256
```

Metadata changes do not change `content_hash`; text changes do. `unit_id` identifies structure, while `content_hash` detects body changes.

## Evaluation data

`evals/data/questions.json` contains 22 manually specified cases: 11 answerable and 11 expected-refusal cases. Labels include relevant unit IDs, expected answer substrings, and (for valid calculations) expected expression/value. The refusal set includes absent facts, temporal mismatches, incompatible units, ambiguous periods, and deliberately unsupported multi-period/multi-metric requests. Nonempty gold on a refusal case means that relevant evidence exists for retrieval evaluation, not that the requested operation is valid. All unit references are validated against parsed units before CLI evaluation; broken or duplicate gold is a data error, not a retrieval miss.

The same synthetic documents are used for indexing and evaluation because this is a component regression set. There is no train/test split and no learned model training. Metrics therefore demonstrate code behavior on this fixed set only, not generalization.

## Intended use and risks

Use for software tests, retrieval/workflow experiments, and schema examples. Do not use as financial ground truth. Expand with licensed or synthetic sources only, retain provenance, review labels independently, and separate future training/tuning documents from evaluation documents.
