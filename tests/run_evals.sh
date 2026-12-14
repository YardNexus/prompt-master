#!/usr/bin/env bash
# Run the prompt-master behavioural evals with the Claude Code CLI and grade them.
#
# These are real, billed model runs (one `claude -p` call per case).
#
# Usage:
#   tests/run_evals.sh [--ref GIT_REF] [--model MODEL] [--cases a,b] [--out DIR]
#
#   --ref    Evaluate SKILL.md + references/ as they were at GIT_REF (default: working tree).
#   --model  Model for the runs (default: claude-sonnet-5-5).
#   --cases  Comma-separated case folder names under evals/ (default: all).
#   --out    Results directory (default: tests/results/<ref-or-worktree>-<timestamp>).
#
# Before/after comparison:
#   tests/run_evals.sh --ref faf9403 --out tests/results/before   # pin the pre-change commit
#   tests/run_evals.sh --out tests/results/after
#   python3 tests/output_checks.py tests/results/after --baseline tests/results/before
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
REF=""
MODEL="claude-sonnet-5-5"
CASES=""
OUT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --ref) REF="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --cases) CASES="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done

STAMP="$(date +%Y%m%d-%H%M%S)"
LABEL="${REF:-worktree}"
OUT="${OUT:-$REPO/tests/results/${LABEL//\//_}-$STAMP}"
mkdir -p "$OUT"

# Stage the skill under test in an isolated directory.
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/pm-eval.XXXXXX")"
trap 'rm -rf "$STAGE"' EXIT
if [[ -n "$REF" ]]; then
  git -C "$REPO" archive "$REF" SKILL.md references | tar -x -C "$STAGE"
else
  cp "$REPO/SKILL.md" "$STAGE/" && cp -R "$REPO/references" "$STAGE/"
fi

SYSTEM="$STAGE/SYSTEM.md"
{
  echo "You have the prompt-master skill loaded. Follow it exactly for this request."
  echo "Its reference files are in ./references; read them with the Read tool when the skill says to."
  echo "Do not ask clarifying questions in this run: the request states the target tool and model."
  echo
  cat "$STAGE/SKILL.md"
} > "$SYSTEM"

if [[ -n "$CASES" ]]; then
  IFS=',' read -r -a CASE_LIST <<< "$CASES"
else
  CASE_LIST=()
  for d in "$REPO"/evals/*/; do CASE_LIST+=("$(basename "$d")"); done
fi

echo "Skill: ${LABEL} · Model: ${MODEL} · Output: ${OUT}"
for case in "${CASE_LIST[@]}"; do
  pf="$REPO/evals/$case/prompt.md"
  [[ -f "$pf" ]] || { echo "skip $case (no prompt.md)"; continue; }
  # Strip the settings block (first '---' ... '---').
  body="$(awk 'BEGIN{n=0} /^---$/ && n<2 {n++; next} n>=2 {print}' "$pf")"
  echo "-> $case"
  (
    cd "$STAGE"
    claude -p "$body" \
      --model "$MODEL" \
      --append-system-prompt "$(cat "$SYSTEM")" \
      --disable-slash-commands \
      --setting-sources project \
      --allowed-tools Read \
      --output-format text < /dev/null
  ) > "$OUT/$case.md" 2> "$OUT/$case.stderr" || echo "   (claude exited non-zero; see $case.stderr)"
done

echo
python3 "$REPO/tests/output_checks.py" "$OUT" || true
