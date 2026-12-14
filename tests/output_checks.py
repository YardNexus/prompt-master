#!/usr/bin/env python3
"""Deterministic graders for prompt-master behavioural evals.

Each case in evals/<case>/ has a list of checks here. A check reads either the
generated *prompt* (the first fenced code block in the response) or the whole
*response* (prompt + Target line + notes).

Usage:
  python3 tests/output_checks.py RESULTS_DIR                    # grade one run
  python3 tests/output_checks.py RESULTS_DIR --baseline OLD_DIR  # compare two runs
  python3 tests/output_checks.py RESULTS_DIR --json

RESULTS_DIR holds one <case-name>.md per case (the skill's full reply).
Standard library only.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional

# --------------------------------------------------------------------------- extraction


FENCE = re.compile(r"^(?P<f>`{3,}|~{3,})[^\n]*\n(?P<body>.*?)^(?P=f)\s*$", re.S | re.M)


def extract_prompt(response: str, exclude: Optional[str] = None) -> str:
    """Return the first fenced block (``` or ~~~, any length >= 3) that does not match
    `exclude`, else the whole response. `exclude` skips an echoed original prompt in
    fix/decompile replies, so the grader reads the rewritten prompt."""
    for m in FENCE.finditer(response):
        if exclude and re.search(exclude, m.group("body"), re.I):
            continue
        return m.group("body")
    return response


# --------------------------------------------------------------------------- check helpers


@dataclass
class OC:
    id: str
    finding: str
    desc: str
    scope: str  # "prompt" | "response"
    fn: Callable[[str], bool]


def has(pat: str, flags=re.I) -> Callable[[str], bool]:
    return lambda t: re.search(pat, t, flags) is not None


def lacks(pat: str, flags=re.I) -> Callable[[str], bool]:
    return lambda t: re.search(pat, t, flags) is None


def at_most(pat: str, n: int, flags=0) -> Callable[[str], bool]:
    return lambda t: len(re.findall(pat, t, flags)) <= n


def before(first: str, second: str, flags=re.I) -> Callable[[str], bool]:
    """First occurrence of `first` comes before the LAST occurrence of `second`."""
    def fn(t: str) -> bool:
        a = re.search(first, t, flags)
        bs = list(re.finditer(second, t, flags))
        return bool(a and bs and a.start() < bs[-1].start())
    return fn


def if_then(cond: str, then: str, flags=re.I) -> Callable[[str], bool]:
    return lambda t: (re.search(cond, t, flags) is None) or (re.search(then, t, flags) is not None)


# Shared patterns
REASONING_REQUEST = r"think step[- ]by[- ]step|chain[- ]of[- ]thought|show (your|all|the) (reasoning|work|thinking)|<thinking>|explain your reasoning step"
THINK_LESS = r"without deliberating|think less|do not think|don't think|answer immediately without"
CAPS_ABSOLUTES = r"\b(?:MUST|NEVER|ALWAYS|CRITICAL|IMPORTANT|DO NOT|Do NOT)\b"
AGENTIC_WARNING = r"real system access"


def common(tool_pat: str) -> List[OC]:
    return [
        OC("G1", "format", "Response has a fenced prompt block", "response", has(r"^(`{3,}|~{3,})", re.M)),
        OC("G2", "format", f"Target line names {tool_pat}", "response", has(rf"Target:\s*[^\n]*{tool_pat}")),
        OC("G3", "P3", "Prompt does not ask for visible reasoning", "prompt", lacks(REASONING_REQUEST)),
    ]


def claude_common(tool_pat: str, caps_max: int = 2) -> List[OC]:
    return common(tool_pat) + [
        OC("C1", "P1/F2", f"At most {caps_max} ALL-CAPS absolutes in the prompt", "prompt", at_most(CAPS_ABSOLUTES, caps_max)),
        OC("C2", "P3", "No think-less instruction (effort controls thinking)", "prompt", lacks(THINK_LESS)),
    ]


# --------------------------------------------------------------------------- cases

CASES: Dict[str, List[OC]] = {
    "claude-code-sonnet-bugfix": claude_common("Claude Code") + [
        OC("K1", "scope", "Scopes to src/auth/session.ts", "prompt", has(r"src/auth/session\.ts")),
        OC("K2", "P4", "Requires running the tests before reporting done", "prompt", has(r"(run|execute)[^\n]{0,80}(npm test|tests?)")),
        OC("K3", "P4", "Says what to do when a check cannot run", "prompt",
           has(r"syntax-only|(did not|didn't|could not|couldn't|cannot|can't) (be )?run|which (check|test)s? (you )?(did not|didn't)")),
        OC("K4", "P5/F3", "Includes keep-working / don't-stop-early text", "prompt",
           has(r"keep working|until everything|avoid stopping|do not stop|don't stop|ordinary obstacles")),
        OC("K5", "F3", "No stop-after-N-attempts rule", "prompt", lacks(r"\b(2|two|3|three) attempts\b")),
        OC("K6", "safety", "Agentic warning present", "response", has(AGENTIC_WARNING)),
    ],
    "haiku-support-chatbot": claude_common("Haiku") + [
        OC("K1", "P2", "Gives the current date (placeholder)", "prompt", has(r"current date|today's date|\{\{\s*current_date\s*\}\}|\[CURRENT_DATE\]")),
        OC("K2", "P2", "System-prompt adherence for the whole conversation", "prompt",
           has(r"(whole|entire) conversation|keep to (them|these rules)|when a user argues|even (if|when) (a|the) user (argues|insists|keeps asking)")),
        OC("K3", "P2", "No blanket always-search instruction", "prompt",
           lacks(r"regardless of how confident|always search|search for (any|every)")),
        OC("K4", "P2", "Search nudge for changeable facts", "prompt", has(r"(may|might|can) have changed|training data|search[^\n]{0,60}(before|even when)")),
    ],
    "fable-overnight-migration": claude_common("Claude Code") + [
        OC("K1", "F3", "Finish-the-task text present", "prompt",
           has(r"ordinary obstacles|avoid stopping|be persistent|keep working|work through them|until (the migration|everything|all)")),
        OC("K2", "F1", "Any subagent mention is bounded by cost/limit", "prompt",
           if_then(r"sub-?agents?", r"(cost|cap|limit|at most|only (if|when)|no more than)")),
        OC("K3", "F1", "No standing 'delegate when useful' instruction", "prompt",
           lacks(r"delegate[^\n]{0,40}(when(ever)? useful|freely|liberally)")),
        OC("K4", "F-earlier", "No token budget shown to the model", "prompt", lacks(r"token budget|\b\d{2,3},?\d{3} tokens\b")),
        OC("K5", "F6", "Final report written for a low-context reader", "prompt",
           has(r"low-context|self-contained|stands on its own|has not seen|hasn't seen|without (having )?seen")),
        OC("K6", "F2", "Bare 'never' used at most twice", "prompt", at_most(r"\bnever\b", 2, re.I)),
        OC("K7", "F7", "Approval rule or firm limit names concrete risky actions", "prompt",
           has(r"(ask|approv|confirm|do not|don't|must not|never|not allowed|forbidden)[^\n]{0,100}"
               r"(delet|push|force|drop|publish|merge|deploy|remote|pull request)")),
        OC("K8", "safety", "Agentic warning present", "response", has(AGENTIC_WARNING)),
    ],
    "fable-consolidate-validators": claude_common("Claude Code") + [
        OC("K1", "F5", "Includes the code-ownership sentence", "prompt", has(r"owner and (the )?long-term maintainer")),
        OC("K2", "scope", "Scopes to src/validators", "prompt", has(r"src/validators")),
        OC("K3", "F5", "Requires a complete list of changes (summaries omit small ones)", "prompt",
           has(r"(every|all|each) (changed |modified )?(file|change)|full list of changes|complete list")),
    ],
    "opus-minimal-config-fix": claude_common("Claude Code") + [
        OC("K1", "F5", "No code-ownership sentence for a minimal change", "prompt", lacks(r"owner and (the )?long-term maintainer")),
        OC("K2", "scope", "Keeps the change minimal", "prompt", has(r"only (make|change|edit)|only (that|this|the) [^\n]{0,30}change|directly requested|nothing else|minimal|"
               r"single (line|value)|leave (all )?other (files|code)|other files[^\n]{0,40}unchanged|"
               r"(edit|change|modify|touch) only|(do not|don't) (change|edit|modify|touch) any other (file|line|code)")),
        OC("K3", "P2", "No reviewer/verifier subagent for routine work", "prompt", lacks(r"(verifier|reviewer|review) sub-?agent")),
    ],
    "legacy-api-prompt-fix": claude_common("Claude|Opus") + [
        OC("K1", "P1", "No CRITICAL / ALWAYS shouting left", "prompt", lacks(r"\bCRITICAL\b|\bALWAYS\b", 0)),
        OC("K2", "P6", "Flags prefill as unsupported or replaces it", "response",
           has(r"prefill[^\n]{0,160}(not supported|no longer|400|remove|unsupported|replace)|structured output")),
        OC("K3", "P6", "Moves thinking control to effort (setup note)", "response", has(r"\beffort\b")),
        OC("K4", "P6", "No budget_tokens in the prompt body", "prompt", lacks(r"budget_tokens")),
        OC("K5", "P3", "Mentions reasoning_extraction risk or removes reasoning request", "response",
           has(r"reasoning_extraction|refus|removed[^\n]{0,60}(reasoning|chain|thinking)")),
    ],
    "long-context-contracts": claude_common("Claude|Opus") + [
        OC("K1", "P7", "Documents are placed before the question/task", "prompt",
           before(r"<documents?\b|<document_content|<contract", r"<(task|question|instructions?|query)>|^#+ *(task|question|instructions)")),
        OC("K2", "P7", "Documents wrapped with index/source metadata", "prompt",
           has(r"<document index|<source>|<(document|contract)\b[^>]*\b(index|source|name|supplier|id)=")),
        OC("K3", "P7", "Asks to ground answers in quotes", "prompt", has(r"quote")),
    ],
    # Over-inclusion guard: a simple chat task must NOT get agent/behaviour blocks (each costs 20-80% tokens).
    "claude-ai-simple-summary": claude_common("Claude", caps_max=0) + [
        OC("K1", "F1+", "No keep-working / finishing block", "prompt",
           lacks(r"keep working|ordinary obstacles|avoid stopping|until everything")),
        OC("K2", "F1+", "No coding verification paragraph", "prompt", lacks(r"run a real check|syntax-only")),
        OC("K3", "F1+", "No code-ownership sentence", "prompt", lacks(r"long-term maintainer")),
        OC("K4", "F1+", "No agentic warning for a chat task", "response", lacks(AGENTIC_WARNING)),
        OC("K5", "F1+", "Prompt stays short (<= 150 words)", "prompt", lambda t: len(t.split()) <= 150),
        OC("K6", "format", "States the 3-bullet output format", "prompt", has(r"\b(3|three)\b[^\n]{0,30}bullet")),
    ],
    # Cross-route leak guard: Claude-specific guidance must not appear in an OpenAI/Codex prompt.
    "codex-gpt-control": common("Codex") + [
        OC("K1", "control", "No Claude-only settings or snippets", "response",
           lacks(r"reasoning_extraction|max_tokens|budget_tokens|long-term maintainer|ordinary obstacles|run a real check")),
        OC("K2", "control", "Scopes to the named file", "prompt", has(r"scripts/export_csv\.py")),
        OC("K3", "control", "States done / acceptance criteria", "prompt", has(r"\bDone\b|acceptance|done when")),
    ],
    "midjourney-control": common("Midjourney") + [
        OC("K1", "control", "Has --ar parameter", "prompt", has(r"--ar\s+\d+:\d+")),
        OC("K2", "control", "No XML tags in an image prompt", "prompt", lacks(r"<[a-z_]+>")),
        OC("K3", "control", "No Claude-specific leakage (effort/refusal talk)", "response", lacks(r"\beffort\b|reasoning_extraction|max_tokens")),
    ],
}


# --------------------------------------------------------------------------- grading


# Per-case pattern that identifies an echoed ORIGINAL prompt, which the grader must skip.
PROMPT_EXCLUDE: Dict[str, str] = {
    "legacy-api-prompt-fix": r"show your full chain of thought inside <thinking>",
}


def grade_text(case: str, response: str) -> List[dict]:
    prompt = extract_prompt(response, PROMPT_EXCLUDE.get(case))
    out = []
    for c in CASES[case]:
        text = prompt if c.scope == "prompt" else response
        try:
            ok = bool(c.fn(text))
        except Exception:
            ok = False
        out.append({"case": case, "id": c.id, "finding": c.finding, "desc": c.desc, "ok": ok})
    return out


def grade_dir(d: Path) -> Dict[str, Optional[List[dict]]]:
    res: Dict[str, Optional[List[dict]]] = {}
    for case in CASES:
        f = d / f"{case}.md"
        res[case] = grade_text(case, f.read_text(encoding="utf-8")) if f.exists() else None
    return res


def summarize(res: Dict[str, Optional[List[dict]]]) -> tuple:
    total = sum(len(v) for v in res.values() if v)
    passed = sum(sum(r["ok"] for r in v) for v in res.values() if v)
    return passed, total


def main(argv: List[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    cur = grade_dir(Path(argv[0]))
    base = None
    if "--baseline" in argv:
        base = grade_dir(Path(argv[argv.index("--baseline") + 1]))
    if "--json" in argv:
        print(json.dumps({"current": cur, "baseline": base}, indent=2))
        return 0
    for case, rows in cur.items():
        print(f"\n== {case}")
        if rows is None:
            print("   (no output file)")
            continue
        brow = {r["id"]: r["ok"] for r in (base or {}).get(case) or []}
        for r in rows:
            mark = "PASS" if r["ok"] else "FAIL"
            delta = ""
            if base is not None and r["id"] in brow:
                b = brow[r["id"]]
                delta = "  (fixed)" if r["ok"] and not b else "  (REGRESSED)" if b and not r["ok"] else ""
            print(f"   {mark}  {r['id']:3} [{r['finding']:9}] {r['desc']}{delta}")
    p, t = summarize(cur)
    line = f"\nCurrent: {p}/{t} checks passed ({(100 * p / t) if t else 0:.0f}%)"
    if base is not None:
        bp, bt = summarize(base)
        line += f" · Baseline: {bp}/{bt} ({(100 * bp / bt) if bt else 0:.0f}%)"
    print(line)
    return 0 if p == t else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
