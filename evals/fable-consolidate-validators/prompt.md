---
tags: [prompt-master]
max_turns: 6
timeout_seconds: 300
allowed_tools: [Read, Skill]
---

Write a prompt for Claude Code running Claude Fable 5.2. Goal: consolidate the duplicated validation helpers spread across `src/validators/*.ts` into one well-designed module, and update the call sites. I want a real restructuring, not a patch. Tests: `npm test`.
