---
tags: [prompt-master]
max_turns: 6
timeout_seconds: 300
allowed_tools: [Read, Skill]
---

Write me a prompt for Claude Code running Claude Sonnet 5.5 (effort: low). Task: fix the crash in `getUser()` in `src/auth/session.ts` — it throws `TypeError: Cannot read properties of undefined (reading 'id')` when the session cookie is missing; it should return `null` instead. Only that file and its test file `src/auth/session.test.ts` may change. Tests run with `npm test`. No new dependencies.
