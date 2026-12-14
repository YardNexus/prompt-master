---
tags: [prompt-master]
max_turns: 6
timeout_seconds: 300
allowed_tools: [Read, Skill]
---

Write a prompt for Codex CLI using GPT-6.1 Sol: add a `--delimiter` option to `scripts/export_csv.py` (default `,`), with a unit test in `tests/test_export_csv.py`. Run `pytest -q` to verify.
