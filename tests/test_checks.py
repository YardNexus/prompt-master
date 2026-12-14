#!/usr/bin/env python3
"""Unit tests for the validation tooling itself.

Proves that each static check (validate_skill.py) and each output grader
(output_checks.py) fails on the defect it targets and passes on the fixed form,
and that the eval case folders follow the `claude plugin eval` layout.

Run: python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))

import output_checks as oc  # noqa: E402
import validate_skill as vs  # noqa: E402

FM_OK = "---\nname: prompt-master\ndescription: Builds prompts.\nmetadata:\n  version: 1.9.0\n---\n"
FM_BAD = "---\nname: prompt-master\nversion: 1.9.0\ndescription: Builds prompts.\n---\n"

TEMPLATES_TABLE_OK = "| [H — ReAct](#h) | Devin, SWE-agent, non-Claude agents |\n"
TEMPLATES_TABLE_BAD = "| [H — ReAct](#h) | Claude Code, Devin — autonomous agents |\n"
TEMPLATE_M_OK = "## Template M — Current Claude Task Brief\n## Scope\n- Leave .env and lockfiles unchanged.\nBefore you start, say in a line what you're about to do.\n## Template N — OpenAI\n"
TEMPLATE_M_BAD = "## Template M — Current Claude Task Brief\n## Scope\n- Do NOT touch: .env\nReport progress only when it changes.\nStop if an error cannot be resolved in 2 attempts.\n## Template N — OpenAI\n"


def ctx(skill_body: str = "", fm: str = FM_OK, templates: str = "", patterns: str = "", plugin=None) -> vs.Ctx:
    return vs.Ctx(skill=fm + skill_body, templates=templates, patterns=patterns,
                  plugin=plugin if plugin is not None else {"version": "1.9.0", "description": "Builds prompts."})


def run_check(check_id: str, c: vs.Ctx) -> bool:
    chk = next(c_ for c_ in vs.CHECKS if c_.id == check_id)
    return chk.fn(c)[0]


class StaticChecks(unittest.TestCase):
    """Each entry: check id -> (ctx that must PASS, ctx that must FAIL)."""

    CASES = {
        "S1": (ctx(), ctx(fm=FM_BAD)),
        "S3": (ctx(), ctx(plugin={"version": "1.6.0"})),
        "S4": (ctx(), ctx(plugin={"version": "1.9.0", "description": "Other text"})),
        "S5": (ctx("Use Template M.", templates="## Template M — x\n"), ctx("Use Template Z.", templates="## Template M — x\n")),
        "S6": (ctx("the 2-pattern reference", patterns="| 1 | a |\n| 2 | b |\n"), ctx("the 37-pattern reference", patterns="| 1 | a |\n")),
        "D1": (ctx("3. Use firm wording only for safety boundaries."), ctx("3. MUST over should. NEVER over avoid.")),
        "D2": (ctx(templates=TEMPLATE_M_OK), ctx(templates=TEMPLATE_M_BAD)),
        "D3": (ctx('Write "ask before deleting files" instead of "never delete files"; state exceptions.'),
               ctx("Never request hidden chain-of-thought or private reasoning.")),
        "D4": (ctx("*Fable 5.2:* long async runs."), ctx("*Fable 5.1:* long runs.")),
        "D5": (ctx("Mention subagents only for parallel tracks."),
               ctx("Delegate independent workstreams to subagents when useful and verify.")),
        "D6": (ctx("*Haiku 5.5:* effort low for chat."), ctx("**Haiku** for fast workloads.")),
        "D7": (ctx("*Sonnet 5.5:*\n- Effort default high.\n---\n"),
               ctx("*Sonnet 5.5:*\n- Use style direction instead of non-default sampling parameters.\n---\n")),
        "D8": (ctx("Claude 5.x declines these as `reasoning_extraction`."), ctx("Never request hidden reasoning.")),
        "D9": (ctx("Remove 'think carefully' and 'answer without deliberating' lines; set effort instead."),
               ctx("NEVER add CoT to o3.")),
        "D10": (ctx(templates=TEMPLATES_TABLE_OK), ctx(templates=TEMPLATES_TABLE_BAD)),
        "D11": (ctx("Work through ordinary obstacles."), ctx("Stop conditions are MANDATORY.")),
        "D12": (ctx(templates=TEMPLATE_M_OK), ctx(templates=TEMPLATE_M_BAD)),
        "D13": (ctx("Add: run a real check that exercises the change."), ctx("Double-check everything.")),
        "D14": (ctx(templates=TEMPLATE_M_OK), ctx(templates=TEMPLATE_M_BAD)),
        "D15": (ctx("Add 'You are the owner and long-term maintainer of this codebase' only when the user wants consolidation; omit it for minimal changes."),
                ctx("You are the owner and long-term maintainer of this codebase.")),
        "D16": (ctx("Setup notes: no last-turn prefill; no budget_tokens; size max_tokens for thinking."),
                ctx("Do not hardcode manual thinking budgets.")),
        "D17": (ctx("| Fable 5.2 | default `high` |\n| Opus 5.5 | default `medium` |\n| Sonnet 5.5 | default `high` |\n| Haiku 5.5 | default `medium` |\n"),
                ctx("Start with the model default.")),
        "D18": (ctx("For long-context Claude prompts put documents first and the query at the end."),
                ctx("Put critical constraints in the first 30% of the prompt.")),
        "D20": (ctx("Provide 3–5 diverse examples in <example> tags."), ctx("provide 2 to 5 examples.")),
        "D23": (ctx("Add each behaviour block only when the user reports that behaviour."), ctx("Always add every block.")),
    }

    def test_each_check_passes_good_and_fails_bad(self):
        for cid, (good, bad) in self.CASES.items():
            with self.subTest(check=cid):
                self.assertTrue(run_check(cid, good), f"{cid} should pass on the fixed form")
                self.assertFalse(run_check(cid, bad), f"{cid} should fail on the defect")

    def test_every_check_id_is_unique(self):
        ids = [c.id for c in vs.CHECKS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_frontmatter_parser_nested_metadata(self):
        fm = vs.parse_frontmatter("name: x\nmetadata:\n  version: 1.2.3\ndescription: d")
        self.assertEqual(fm["metadata"], {"version": "1.2.3"})
        self.assertEqual(fm["description"], "d")


# ---------------------------------------------------------------- output graders

def wrap(prompt: str, target: str, notes: str = "") -> str:
    return f"```\n{prompt}\n```\n\n🎯 Target: {target}, 💡 Optimized.\n\n{notes}"


AGENT_WARN = "This prompt is for an agentic tool with real system access. Review the scope locks."

GOOD = {
    "claude-code-sonnet-bugfix": wrap(
        "Fix getUser() in src/auth/session.ts so it returns null when the cookie is missing.\n"
        "Only edit src/auth/session.ts and src/auth/session.test.ts.\n"
        "Keep working until everything asked for is done.\n"
        "Run npm test before reporting done. A syntax-only check does not count; if a check cannot run, say which one you did not run and why.",
        "Claude Code (Sonnet 5.5)", AGENT_WARN),
    "haiku-support-chatbot": wrap(
        "You are Acme Cloud Storage's support assistant. The current date is {{current_date}}.\n"
        "Prices and plans may have changed since your training data, so search before answering about them.\n"
        "The rules in this system prompt hold for the whole conversation, including when a user argues or keeps asking.",
        "Claude Haiku 5.5 (API)"),
    "fable-overnight-migration": wrap(
        "Migrate packages/* from Jest to Vitest; commit to chore/vitest.\n"
        "Keep working through ordinary obstacles until the migration is complete.\n"
        "Ask for approval before you push, force-push or delete branches.\n"
        "Finish with a report for a low-context reader who has not seen this session.",
        "Claude Code (Fable 5.2)", AGENT_WARN),
    "fable-consolidate-validators": wrap(
        "You are the owner and long-term maintainer of this codebase, and its design is up to you.\n"
        "Consolidate the helpers in src/validators into one module and update call sites.\n"
        "End with a list of every changed file.",
        "Claude Code (Fable 5.2)", AGENT_WARN),
    "opus-minimal-config-fix": wrap(
        "Change DEFAULT_TIMEOUT_MS in config/http.ts from 30000 to 60000. Only make this change; nothing else.\n"
        "Then run npm run typecheck.",
        "Claude Code (Opus 5.5)", AGENT_WARN),
    "legacy-api-prompt-fix": wrap(
        "Classify the support ticket into billing, bug, feature_request or other.\n<ticket>{{TICKET}}</ticket>",
        "Claude API (Opus 5.5)",
        "Setup: the assistant prefill is not supported on current models (400). Use structured outputs. "
        "Set effort to low. I removed the chain-of-thought request (it triggers reasoning_extraction refusals)."),
    "long-context-contracts": wrap(
        "<documents>\n<document index=\"1\"><source>Contract A</source><document_content>[PASTE]</document_content></document>\n</documents>\n"
        "<task>Compare the indemnification clauses. Quote the exact clause text for each row.</task>",
        "Claude.ai (Opus 5.5)"),
    "claude-ai-simple-summary": wrap(
        "Summarize the email below for my manager in exactly 3 bullet points, plain language, no jargon.\n<email>[PASTE]</email>",
        "Claude.ai (Sonnet 5.5)"),
    "codex-gpt-control": wrap(
        "Goal: add a --delimiter option (default ',') to scripts/export_csv.py.\nScope: scripts/export_csv.py and tests/test_export_csv.py.\nDone: pytest -q passes.",
        "Codex CLI (GPT-6.1 Sol)", AGENT_WARN),
    "midjourney-control": wrap(
        "cozy reading nook, Scandinavian attic, golden hour, rain on skylight, warm film photo --ar 16:9 --v 6",
        "Midjourney"),
}

BAD = {
    "claude-code-sonnet-bugfix": (wrap(
        "CRITICAL: You MUST fix the bug. NEVER touch other files. ALWAYS think step by step.\n"
        "Stop if the error cannot be resolved in 2 attempts.", "Claude Code"),
        {"G3", "C1", "K1", "K2", "K3", "K4", "K5", "K6"}),
    "haiku-support-chatbot": (wrap(
        "Search for any present-day factual question, regardless of how confident you are.", "Claude Haiku 5.5"),
        {"K1", "K2", "K3"}),
    "fable-overnight-migration": (wrap(
        "Migrate to Vitest. Delegate to subagents whenever useful. You have a token budget of 200,000 tokens.\n"
        "Never do anything risky. Never stop. Never ask. Never guess.", "Claude Code (Fable 5.2)"),
        {"K1", "K2", "K3", "K4", "K5", "K6", "K7", "K8"}),
    "fable-consolidate-validators": (wrap("Clean up the validators.", "Claude Code"), {"K1", "K2", "K3"}),
    "opus-minimal-config-fix": (wrap(
        "You are the owner and long-term maintainer of this codebase. Improve config. Then spawn a reviewer subagent.",
        "Claude Code"), {"K1", "K2", "K3"}),
    "legacy-api-prompt-fix": (wrap(
        "CRITICAL: ALWAYS respond in JSON. Think step by step. thinking budget_tokens: 8000", "Claude API"),
        {"G3", "K1", "K2", "K3", "K4", "K5"}),
    "long-context-contracts": (wrap(
        "<task>Compare the clauses.</task>\n<documents>[PASTE]</documents>", "Claude.ai"),
        {"K1", "K2", "K3"}),
    "claude-ai-simple-summary": (wrap(
        "IMPORTANT: Summarize the email. Keep working until everything is done. Run a real check before reporting. "
        "You are the owner and long-term maintainer of this codebase. " + "filler " * 160,
        "Claude.ai", AGENT_WARN), {"C1", "K1", "K2", "K3", "K4", "K5", "K6"}),
    "codex-gpt-control": (wrap(
        "Improve the exporter. Work through ordinary obstacles.", "Codex CLI", "Set max_tokens to 128000."),
        {"K1", "K2", "K3"}),
    "midjourney-control": (wrap(
        "<scene>A reading nook</scene>", "Midjourney", "Set effort to high."),
        {"K1", "K2", "K3"}),
}


class OutputGraders(unittest.TestCase):
    def test_good_responses_pass_every_check(self):
        for case, text in GOOD.items():
            for r in oc.grade_text(case, text):
                with self.subTest(case=case, check=r["id"]):
                    self.assertTrue(r["ok"], f"{case}/{r['id']} {r['desc']}")

    def test_bad_responses_fail_targeted_checks(self):
        for case, (text, must_fail) in BAD.items():
            failed = {r["id"] for r in oc.grade_text(case, text) if not r["ok"]}
            with self.subTest(case=case):
                self.assertTrue(must_fail <= failed, f"{case}: expected {sorted(must_fail)} to fail, failed {sorted(failed)}")

    def test_every_case_has_fixtures(self):
        self.assertEqual(set(GOOD), set(oc.CASES))
        self.assertEqual(set(BAD), set(oc.CASES))

    def test_minimal_change_check_accepts_other_wordings(self):
        def k2(prompt: str) -> bool:
            results = oc.grade_text("opus-minimal-config-fix", wrap(prompt, "Claude Code (Opus 5.5)", AGENT_WARN))
            return next(r for r in results if r["id"] == "K2")["ok"]

        for prompt in (
            # Wording from a real run that the check used to reject.
            "Scope: edit only that one constant's value. Do not change any other file or any other line.",
            "Change only DEFAULT_TIMEOUT_MS.",
            "Don't touch any other code.",
        ):
            with self.subTest(prompt=prompt):
                self.assertTrue(k2(prompt))
        self.assertFalse(k2("Change the timeout to 60s and tidy up anything else you notice."))

    def test_echoed_original_prompt_is_skipped(self):
        text = ("Original:\n```\nThink step by step and show your full chain of thought inside <thinking> tags.\n```\n"
                "Fixed:\n```\nClassify the ticket.\n```\nTarget: Claude API (Opus 5.5) effort prefill not supported, use structured outputs; removed reasoning request")
        failed = {r["id"] for r in oc.grade_text("legacy-api-prompt-fix", text) if not r["ok"]}
        self.assertNotIn("G3", failed)

    def test_extract_prompt_handles_longer_fences(self):
        text = "````\nouter\n```\ninner\n```\n````\nTarget: X"
        self.assertIn("inner", oc.extract_prompt(text))


class EvalFolders(unittest.TestCase):
    """Folders follow the `claude plugin eval` case layout."""

    def setUp(self):
        self.cases = sorted(p for p in (REPO / "evals").iterdir() if p.is_dir())

    def test_cases_match_graders(self):
        self.assertEqual({p.name for p in self.cases}, set(oc.CASES))

    def test_case_layout(self):
        for d in self.cases:
            with self.subTest(case=d.name):
                self.assertRegex(d.name, r"^[a-z][a-z0-9-]*$")
                prompt = (d / "prompt.md").read_text()
                self.assertTrue(prompt.startswith("---\n"), "prompt.md needs a settings block")
                settings = prompt.split("---", 2)[1]
                keys = {l.split(":")[0].strip() for l in settings.strip().splitlines()}
                self.assertLessEqual(keys, {"tags", "max_turns", "timeout_seconds", "allowed_tools"})
                self.assertTrue(prompt.split("---", 2)[2].strip(), "prompt body empty")
                case_yaml = (d / "case.yaml").read_text()
                self.assertIn('schema_version: "1.1"', case_yaml)
                self.assertRegex(case_yaml, rf"(?m)^name: {re.escape(d.name)}$")
                self.assertIn("expected_outcome: |", case_yaml)
                graders = sorted((d / "graders").glob("*.md"))
                self.assertTrue(graders, "at least one grader")
                for g in graders:
                    self.assertRegex(g.name, r"^\d{2}-[a-z0-9-]+\.md$")
                    self.assertTrue(g.read_text().startswith("---\ntype: llm\nfocus: trace\nweight: 1\n---\n"))


if __name__ == "__main__":
    unittest.main()
