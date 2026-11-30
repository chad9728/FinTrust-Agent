# Contributing

Thank you for improving FinTrust-Agent. Contributions should preserve its evidence-first, bounded, offline baseline.

## Development setup

Python 3.10 or newer is required. Do not add runtime dependencies without first discussing a significant scope change. From the project root:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m fintrust_agent.cli demo
PYTHONPATH=src python -m fintrust_agent.cli evaluate --k 5 --output evals/reports/baseline.json
PYTHONPATH=src python scripts/check_evaluation.py evals/reports/baseline.json
```

No package installation is needed. Use `PYTHONPATH=src` explicitly so test discovery does not depend on test-module import order; `tests/support.py` also provides path assistance for tests that import it.

## Change guidelines

- Keep retrieval scores, ranking, metadata precedence, and content hashing deterministic.
- Never describe lexical hashing as a semantic embedding model or template output as LLM generation.
- Do not introduce arbitrary `eval`, `exec`, unsafe deserialization, or unvalidated tool arguments.
- Preserve `answer`/`evidence`/`refused`/`reason`/tool-trace contracts, or version them with migration documentation.
- Treat tool failures and system errors separately from genuine evidence-based refusals.
- Add focused `unittest` coverage for every bug fix, including boundary and adversarial inputs.
- Evaluate all metric denominators carefully. Empty retrieval gold, system errors, and abnormal loop/limit termination must not be used to inflate scores.
- Never hard-code evaluation predictions or claim unmeasured improvements.

## Data contributions

Use only synthetic, self-created, or properly licensed documents. Retain source URI, version, period, effective date, and license. Do not submit private employer/client data, personal data, credentials, real trading instructions, or material represented falsely as a real company disclosure. Validate every nonempty evaluation `relevant_unit_ids` reference against parsed units.

## Style and review

Use typed, readable standard-library Python and UTF-8 JSON/Markdown. Keep the MVP small; new PDF, network, model, or agent capabilities require explicit design discussion and updated limitation documentation. Run the complete test/demo/evaluation commands and report their actual output in the change description.

By participating, you agree to follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
