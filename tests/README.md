# prompt-master tests

| Layer | Command | Cost | What it proves |
|---|---|---|---|
| Static validation | `python3 tests/validate_skill.py` | free | SKILL.md structure (official validator rules, version sync, references) and content rules from Anthropic's prompting docs. Each check names the review finding it verifies (P1–P10, F1–F7). Exit 1 on any failing `error` check; `--strict` also fails on warnings; `--json` for CI. |
| Tooling unit tests | `python3 -m unittest discover -s tests -v` | free | Every static check and output grader fails on the defect it targets and passes the fixed form; eval folders follow the `claude plugin eval` layout. |
| Behavioural evals | `tests/run_evals.sh [--ref REF] [--model M] [--cases a,b]` | billed (1 `claude -p` run per case) | The skill's actual output: 8 cases in `evals/`, graded deterministically by `tests/output_checks.py`. |

## Before/after comparison

```bash
tests/run_evals.sh --ref faf9403 --out tests/results/before  # pin the pre-change commit, not HEAD
# ... apply the improvements ...
tests/run_evals.sh --out tests/results/after               # working tree
python3 tests/output_checks.py tests/results/after --baseline tests/results/before
```

**What counts as improvement.** Static checks mostly look for the doc phrases the fixes insert: 31/31 shows the edits landed, not that output improved. Only the before/after behavioural runs measure improvement. `output_checks.py` (deterministic, includes the ALL-CAPS and think-less checks) and the LLM graders in `evals/*/graders/` (used by `claude plugin eval`) are different measures; `output_checks.py` is the reference.

`claude-ai-simple-summary` and `codex-gpt-control` guard the other direction: behaviour blocks must not leak into simple chat prompts or into OpenAI routes.

Model output varies between runs. Treat a single run as indicative only; for a decision, run each side 3 times and compare pass rates.

The same `evals/` folders also work with `claude plugin eval .`, which uses the LLM graders in each case's `graders/` folder.
