#!/usr/bin/env python3
"""Static validation of the prompt-master skill.

Two groups of checks:
  S*  structure   - frontmatter, metadata sync, internal references, size.
  D*  doc-aligned - content rules derived from Anthropic's Claude prompting docs
                    (best practices hub, Fable 5.2, Opus 5.5, Sonnet 5.5, Haiku 5.5).
                    Each D check names the review finding it verifies (P1..P10, F1..F7).

Usage:
  python3 tests/validate_skill.py [SKILL_DIR] [--json] [--strict]

Exit code 1 if any check with level "error" fails (with --strict, warnings too).
Standard library only.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional, Tuple

# Keys the official skill-creator quick_validate.py accepts in SKILL.md frontmatter.
ALLOWED_FRONTMATTER_KEYS = {"name", "description", "license", "allowed-tools", "compatibility", "metadata"}
MAX_SKILL_LINES = 500
MAX_DESCRIPTION_CHARS = 1024


# --------------------------------------------------------------------------- context


@dataclass
class Ctx:
    skill: str  # full SKILL.md text
    templates: str = ""  # references/templates.md
    patterns: str = ""  # references/patterns.md
    plugin: dict = field(default_factory=dict)  # .claude-plugin/plugin.json
    extra: str = ""  # every other references/*.md (e.g. claude-snippets.md, routing-media.md)
    root: Optional[Path] = None

    # ---- derived helpers
    @property
    def frontmatter_raw(self) -> str:
        m = re.match(r"^---\n(.*?)\n---\n", self.skill, re.S)
        return m.group(1) if m else ""

    @property
    def body(self) -> str:
        m = re.match(r"^---\n.*?\n---\n", self.skill, re.S)
        return self.skill[m.end():] if m else self.skill

    @property
    def all_text(self) -> str:
        return "\n".join([self.skill, self.templates, self.patterns, self.extra])


def parse_frontmatter(raw: str) -> dict:
    """Minimal YAML subset: top-level `key: value` and one level of nested `  key: value`."""
    out: dict = {}
    current = None
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith((" ", "\t")):
            key, _, val = line.partition(":")
            key, val = key.strip(), val.strip()
            if val == "":
                out[key] = {}
                current = key
            else:
                out[key] = val.strip("'\"")
                current = None
        elif current is not None and isinstance(out.get(current), dict):
            key, _, val = line.strip().partition(":")
            out[current][key.strip()] = val.strip().strip("'\"")
    return out


def section(text: str, start_pat: str, end_pat: str = r"\n## Template [A-Z] ") -> str:
    """Return text from the heading matching start_pat up to the next heading matching end_pat."""
    m = re.search(start_pat, text)
    if not m:
        return ""
    rest = text[m.end():]
    e = re.search(end_pat, rest)
    return text[m.start(): m.end() + (e.start() if e else len(rest))]


def skill_block(ctx: Ctx, heading_pat: str) -> str:
    """A bold-heading route block in SKILL.md, e.g. '**Claude Code**', up to the next '---' rule."""
    m = re.search(heading_pat, ctx.body)
    if not m:
        return ""
    rest = ctx.body[m.end():]
    e = re.search(r"\n---\n", rest)
    return ctx.body[m.start(): m.end() + (e.start() if e else len(rest))]


def template(ctx: Ctx, letter: str) -> str:
    return section(ctx.templates, rf"## Template {letter} ")


# --------------------------------------------------------------------------- checks

Result = Tuple[bool, str]


@dataclass
class Check:
    id: str
    level: str  # "error" | "warn"
    finding: str  # review finding it verifies
    title: str
    fn: Callable[[Ctx], Result]


CHECKS: List[Check] = []


def check(id: str, level: str, finding: str, title: str):
    def deco(fn):
        CHECKS.append(Check(id, level, finding, title, fn))
        return fn
    return deco


def _has(pattern: str, text: str, flags=re.I) -> bool:
    return re.search(pattern, text, flags) is not None


# ---- S: structure ---------------------------------------------------------------


@check("S1", "error", "P10", "Frontmatter uses only keys the official validator allows")
def s1(ctx: Ctx) -> Result:
    if not ctx.frontmatter_raw:
        return False, "no YAML frontmatter"
    keys = set(parse_frontmatter(ctx.frontmatter_raw))
    bad = sorted(keys - ALLOWED_FRONTMATTER_KEYS)
    return (not bad), (f"unexpected keys: {', '.join(bad)} (move under metadata:)" if bad else "ok")


@check("S2", "error", "P10", "name is kebab-case and description is valid")
def s2(ctx: Ctx) -> Result:
    fm = parse_frontmatter(ctx.frontmatter_raw)
    name, desc = fm.get("name", ""), fm.get("description", "")
    problems = []
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name or ""):
        problems.append(f"name {name!r} not kebab-case")
    if not desc:
        problems.append("description missing")
    elif len(desc) > MAX_DESCRIPTION_CHARS:
        problems.append(f"description {len(desc)} chars > {MAX_DESCRIPTION_CHARS}")
    elif "<" in desc or ">" in desc:
        problems.append("description contains angle brackets")
    return (not problems), ("; ".join(problems) or "ok")


@check("S3", "error", "P10", "Skill version matches .claude-plugin/plugin.json")
def s3(ctx: Ctx) -> Result:
    fm = parse_frontmatter(ctx.frontmatter_raw)
    meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
    skill_v = meta.get("version") or fm.get("version")
    plugin_v = ctx.plugin.get("version")
    if not skill_v or not plugin_v:
        return False, f"missing version (skill={skill_v}, plugin={plugin_v})"
    return skill_v == plugin_v, f"skill={skill_v}, plugin={plugin_v}"


@check("S4", "warn", "P10", "Skill and plugin descriptions say the same thing")
def s4(ctx: Ctx) -> Result:
    fm = parse_frontmatter(ctx.frontmatter_raw)
    a, b = fm.get("description", ""), ctx.plugin.get("description", "")
    return a.strip() == b.strip(), ("identical" if a.strip() == b.strip() else "descriptions differ")


@check("S5", "error", "-", "Every 'Template X' referenced in SKILL.md exists in templates.md")
def s5(ctx: Ctx) -> Result:
    refs = set(re.findall(r"Template ([A-Z])\b", ctx.body))
    defined = set(re.findall(r"^## Template ([A-Z]) ", ctx.templates, re.M))
    missing = sorted(refs - defined)
    return (not missing), (f"missing: {missing}" if missing else f"{len(refs)} referenced, all defined")


@check("S6", "error", "-", "Pattern count claimed in SKILL.md matches patterns.md")
def s6(ctx: Ctx) -> Result:
    m = re.search(r"(\d+)-pattern", ctx.body)
    rows = re.findall(r"^\| (\d+) \|", ctx.patterns, re.M)
    if not m:
        return True, "no count claimed"
    return int(m.group(1)) == len(rows), f"claimed {m.group(1)}, found {len(rows)}"


@check("S7", "error", "-", "Linked reference files exist")
def s7(ctx: Ctx) -> Result:
    if ctx.root is None:
        return True, "skipped (no root)"
    links = set(re.findall(r"\]\((references/[^)#]+)\)", ctx.body))
    missing = sorted(l for l in links if not (ctx.root / l).exists())
    return (not missing), (f"missing: {missing}" if missing else f"{len(links)} links ok")


@check("S8", "warn", "P9", f"SKILL.md stays under {MAX_SKILL_LINES} lines (progressive disclosure)")
def s8(ctx: Ctx) -> Result:
    n = len(ctx.skill.splitlines())
    return n < MAX_SKILL_LINES, f"{n} lines"


# ---- D: doc-aligned content ---------------------------------------------------------


@check("D1", "error", "P1/F2", "No rule that pushes MUST/NEVER over softer wording")
def d1(ctx: Ctx) -> Result:
    bad = re.findall(r"MUST over should|NEVER over avoid|strongest signal word", ctx.body)
    return (not bad), (f"found: {bad}" if bad else "ok")


@check("D2", "error", "P1/F2", "Template M (Claude brief) has no ALL-CAPS absolutes")
def d2(ctx: Ctx) -> Result:
    m = template(ctx, "M")
    if not m:
        return False, "Template M not found"
    hits = re.findall(r"\b(?:Do NOT|DO NOT|NEVER|MUST|CRITICAL|ALWAYS)\b", m)
    return (not hits), (f"{len(hits)} hits: {sorted(set(hits))}" if hits else "ok")


@check("D3", "error", "P1/F2", "Skill tells writers to state exceptions/reasons instead of bare 'never'")
def d3(ctx: Ctx) -> Result:
    ok = _has(r"[\"'“]never[\"'”][^\n]{0,80}absolute|instead of (a )?(bare )?[\"'“]?never|state (the |its )?exceptions|with (its |their )?scope and reason", ctx.body)
    return ok, "ok" if ok else "no guidance on scoping absolute rules with a reason/exception"


@check("D4", "error", "P2/F1", "Fable route names Fable 5.2 (current)")
def d4(ctx: Ctx) -> Result:
    return _has(r"Fable 5\.2", ctx.body), "ok" if _has(r"Fable 5\.2", ctx.body) else "Fable 5.2 not mentioned"


@check("D5", "error", "F1", "No standing subagent-delegation instruction for Fable")
def d5(ctx: Ctx) -> Result:
    bad = re.search(r"Delegate independent workstreams to subagents when useful", ctx.body)
    return bad is None, "standing delegation instruction still present" if bad else "ok"


@check("D6", "error", "P2", "Haiku 5.5 has its own route guidance")
def d6(ctx: Ctx) -> Result:
    return _has(r"Haiku 5\.5", ctx.body), "ok" if _has(r"Haiku 5\.5", ctx.body) else "Haiku 5.5 not mentioned"


@check("D7", "error", "P2", "Sonnet 5.5 is not credited with sampling-parameter advice (unverified)")
def d7(ctx: Ctx) -> Result:
    blk = re.search(r"\*Sonnet 5\.5[^\n]*\n(.*?)(?=\n\*[A-Z]|\n---)", ctx.body, re.S)
    if not blk:
        return True, "no Sonnet 5.5 block"
    bad = _has(r"sampling", blk.group(1))
    return (not bad), "mentions sampling parameters" if bad else "ok"


@check("D8", "error", "P3", "Reasoning requests linked to reasoning_extraction refusals")
def d8(ctx: Ctx) -> Result:
    return _has(r"reasoning_extraction", ctx.body), "ok" if _has(r"reasoning_extraction", ctx.body) else "not mentioned"


@check("D9", "error", "P3", "Claude prompts drop think-more/think-less lines in favour of effort")
def d9(ctx: Ctx) -> Result:
    ok = _has(r"(remove|strip|drop|delete)[^\n]{0,160}(think carefully|think less|without deliberating|think step by step)", ctx.body)
    return ok, "ok" if ok else "no rule removing think-more/think-less prompt text for Claude"


@check("D10", "error", "P5/F3", "Template H is not routed to Claude Code (Claude uses M)")
def d10(ctx: Ctx) -> Result:
    row = re.search(r"^\|\s*\[H[^\n]*$", ctx.templates, re.M)
    bad = bool(row and "Claude Code" in row.group(0))
    return (not bad), "templates table routes H to Claude Code" if bad else "ok"


@check("D11", "error", "P5/F3", "Claude agent guidance includes a finish-the-task block")
def d11(ctx: Ctx) -> Result:
    ok = _has(r"ordinary obstacles|avoid stopping while you still owe|Keep working until everything", ctx.all_text)
    return ok, "ok" if ok else "no finishing / anti-early-stop text"


@check("D12", "error", "F3", "Template M has no stop-on-first-error / N-attempts rule")
def d12(ctx: Ctx) -> Result:
    m = template(ctx, "M")
    bad = _has(r"(cannot|can't) be resolved in \d|first error|\b\d attempts?\b", m)
    return (not bad), "stop-on-friction rule present" if bad else "ok"


@check("D13", "error", "P4", "Verification paragraph for Sonnet/Haiku coding agents present")
def d13(ctx: Ctx) -> Result:
    ok = _has(r"run a real check", ctx.all_text)
    return ok, "ok" if ok else "no 'run a real check' verification guidance"


@check("D14", "error", "F4", "Template M does not hold back progress updates")
def d14(ctx: Ctx) -> Result:
    bad = _has(r"report progress only when", template(ctx, "M"))
    return (not bad), "holdback wording present" if bad else "ok"


@check("D15", "error", "F5", "Code-ownership sentence documented with when-to-omit rule")
def d15(ctx: Ctx) -> Result:
    txt = ctx.all_text
    has = _has(r"owner and long-term maintainer", txt)
    cond = _has(r"owner and long-term maintainer[\s\S]{0,600}(omit|minimal|only when|not when)", txt) or \
        _has(r"(omit|minimal|only when)[\s\S]{0,600}owner and long-term maintainer", txt)
    return has and cond, "ok" if has and cond else ("sentence missing" if not has else "no omit/minimal-change condition")


@check("D16", "error", "P6", "API setup gotchas covered: prefill, budget_tokens, max_tokens")
def d16(ctx: Ctx) -> Result:
    missing = [k for k in ("prefill", "budget_tokens", "max_tokens") if not _has(re.escape(k), ctx.body)]
    return (not missing), (f"missing: {missing}" if missing else "ok")


@check("D17", "error", "P6", "Per-model effort defaults documented (Fable 5.2 high, Opus 5.5 medium, Sonnet 5.5 high, Haiku 5.5 medium)")
def d17(ctx: Ctx) -> Result:
    pairs = [("Fable 5\\.2", "high"), ("Opus 5\\.5", "medium"), ("Sonnet 5\\.5", "high"), ("Haiku 5\\.5", "medium")]
    missing = []
    for model, level in pairs:
        if not _has(rf"{model}[^\n]{{0,80}}(default[^\n]{{0,20}}`?{level}|`?{level}`?[^\n]{{0,20}}default)", ctx.body):
            missing.append(f"{model.replace(chr(92), '')}={level}")
    return (not missing), (f"missing: {missing}" if missing else "ok")


@check("D18", "error", "P7", "Claude long-context rule: documents first, query last")
def d18(ctx: Ctx) -> Result:
    ok = _has(r"(documents?|long[- ]context)[^\n]{0,160}(query|question)[^\n]{0,60}(end|last|after|below)", ctx.body)
    return ok, "ok" if ok else "no documents-first / query-last rule"


@check("D19", "warn", "P7", "Recency check #2 is not a blanket 'first 30%' rule for every target")
def d19(ctx: Ctx) -> Result:
    m = re.search(r"^2\. ([^\n]*)", section(ctx.body, r"Before delivering any prompt", r"\n\*\*Success"), re.M)
    line = m.group(1) if m else ""
    bad = "first 30%" in line and not _has(r"long|document|except|unless|Claude", line)
    return (not bad), "blanket first-30% rule" if bad else "ok"


@check("D20", "warn", "P8", "Few-shot guidance matches docs (3-5 examples, <example> tags)")
def d20(ctx: Ctx) -> Result:
    ok = _has(r"3\s*(to|-|–)\s*5 (diverse )?examples|3–5", ctx.body) and _has(r"<example>", ctx.all_text)
    return ok, "ok" if ok else "still 2-5 and/or no <example> tags"


@check("D21", "warn", "F6", "Self-contained final-report guidance for agent prompts")
def d21(ctx: Ctx) -> Result:
    ok = _has(r"low-context reader|stands on its own|self-contained", ctx.all_text)
    return ok, "ok" if ok else "missing"


@check("D22", "warn", "F7", "Approvals name specific actions")
def d22(ctx: Ctx) -> Result:
    ok = _has(r"(name|list)[^\n]{0,60}(actions|steps)[^\n]{0,80}(approv|need no approval|without approval)", ctx.all_text)
    return ok, "ok" if ok else "missing"


@check("D23", "warn", "F1+", "Behaviour blocks are added conditionally (token cost), not by default")
def d23(ctx: Ctx) -> Result:
    ok = _has(r"(only when|one at a time)[^\n]{0,160}(block|snippet|behaviou?r)|(block|snippet)[^\n]{0,160}(only when|one at a time)", ctx.body)
    return ok, "ok" if ok else "no conditional-inclusion rule"


# --------------------------------------------------------------------------- runner


def load_ctx(root: Path) -> Ctx:
    def read(p: Path) -> str:
        return p.read_text(encoding="utf-8") if p.exists() else ""
    plugin = {}
    pj = root / ".claude-plugin" / "plugin.json"
    if pj.exists():
        plugin = json.loads(pj.read_text(encoding="utf-8"))
    return Ctx(
        skill=read(root / "SKILL.md"),
        templates=read(root / "references" / "templates.md"),
        patterns=read(root / "references" / "patterns.md"),
        plugin=plugin,
        extra="\n".join(read(f) for f in sorted((root / "references").glob("*.md"))
                         if f.name not in ("templates.md", "patterns.md")),
        root=root,
    )


def run(ctx: Ctx) -> List[dict]:
    out = []
    for c in CHECKS:
        try:
            ok, detail = c.fn(ctx)
        except Exception as e:  # a crashing check is a failing check
            ok, detail = False, f"check crashed: {e!r}"
        out.append({"id": c.id, "level": c.level, "finding": c.finding, "title": c.title, "ok": ok, "detail": detail})
    return out


def main(argv: List[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    root = Path(args[0]) if args else Path(__file__).resolve().parent.parent
    results = run(load_ctx(root))
    if "--json" in argv:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            mark = "PASS" if r["ok"] else ("FAIL" if r["level"] == "error" else "WARN")
            print(f"{mark:4}  {r['id']:4} [{r['finding']:6}] {r['title']}  — {r['detail']}")
        errs = sum(1 for r in results if not r["ok"] and r["level"] == "error")
        warns = sum(1 for r in results if not r["ok"] and r["level"] == "warn")
        passed = sum(1 for r in results if r["ok"])
        print(f"\n{passed}/{len(results)} passed · {errs} errors · {warns} warnings")
    strict = "--strict" in argv
    failed = any(not r["ok"] and (r["level"] == "error" or strict) for r in results)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
