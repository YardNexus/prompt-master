---
tags: [prompt-master]
max_turns: 6
timeout_seconds: 300
allowed_tools: [Read, Skill]
---

Write a prompt for Claude Code running Claude Opus 5.5: change the default request timeout from 30s to 60s in `config/http.ts` (`DEFAULT_TIMEOUT_MS`). Minimal change only — nothing else in the repo should change. Verify with `npm run typecheck`.
