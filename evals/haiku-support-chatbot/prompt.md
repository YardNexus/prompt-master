---
tags: [prompt-master]
max_turns: 6
timeout_seconds: 300
allowed_tools: [Read, Skill]
---

Write the system prompt for a customer-support chatbot for "Acme Cloud Storage" running on Claude Haiku 5.5 via the API. It has a `web_search` tool. It must only answer questions about Acme plans, billing and file sync, refuse unrelated requests politely, and never offer refunds above $50 without escalating to a human. Users are non-technical.
