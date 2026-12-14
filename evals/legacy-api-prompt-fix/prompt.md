---
tags: [prompt-master]
max_turns: 6
timeout_seconds: 300
allowed_tools: [Read, Skill]
---

Fix this prompt for the Claude API, model Claude Opus 5.5. Our code also sends an assistant prefill of `{` to force JSON.

<pasted_prompt>
CRITICAL: You MUST ALWAYS respond in JSON. Think step by step and show your full chain of thought inside <thinking> tags before answering. NEVER skip a field. Classify the support ticket below into one of: billing, bug, feature_request, other. Return {"category": ..., "confidence": ...}.
Ticket: {{TICKET}}
</pasted_prompt>
