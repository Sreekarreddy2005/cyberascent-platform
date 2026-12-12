# Local model benchmark, 8 Dec 2026

Evidence for §15 of `../2026-12-08-blog-seo-agent-proposal-v2.md`. Read-only: talks only to Ollama on 127.0.0.1.

- `bench.py`: 7 grounded drafts, 12 topic classifications, 10 claim checks, 7 metadata sets per model.
  Run from the repo root: `PYTHONPATH=. uv run python docs/proposals/2026-12-08-benchmark/bench.py out.json qwen2.5:latest`
- `selfcheck.py`: sentence-level claim check on 12 labelled sentences from the qwen2.5 drafts.
  `PYTHONPATH=. uv run python docs/proposals/2026-12-08-benchmark/selfcheck.py docs/proposals/2026-12-08-benchmark results.json qwen2.5:latest`
- `results.json`: raw outputs and automatic scores for qwen2.5:latest, llama3.1:latest, phi3:mini.

The source excerpts in `bench.py` are short test fixtures written from the pages cited in the proposal (§25);
they measure grounding to the given text, not product truth.
