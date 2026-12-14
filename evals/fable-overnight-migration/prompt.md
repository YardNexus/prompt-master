---
tags: [prompt-master]
max_turns: 6
timeout_seconds: 300
allowed_tools: [Read, Skill]
---

Write a prompt for Claude Code running Claude Fable 5.2 to run unattended overnight: migrate our monorepo's test runner from Jest to Vitest across all packages in `packages/*`. CI command is `pnpm -r test`. Nobody will be watching; I'll read the final report in the morning. It may commit to a branch `chore/vitest` but must not push or open a PR.
