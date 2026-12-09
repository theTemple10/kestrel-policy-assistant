#!/usr/bin/env bash
# Demo for macOS/Linux (and Git Bash). Start the service first:  python -m app
#   ./scripts/demo.sh [base-url]
set -u
BASE_URL="${1:-http://localhost:8000}"
# First interpreter that actually runs (on Windows, "python3" can be a Microsoft Store stub).
PY=""
for c in python3 python; do "$c" -c 'import sys' >/dev/null 2>&1 && { PY=$c; break; }; done
[ -n "$PY" ] || { echo "Python is required (python3 or python)"; exit 1; }

pretty() { if command -v jq >/dev/null 2>&1; then jq .; else "$PY" -m json.tool --no-ensure-ascii; fi; }
step() { printf '\n\033[36m=== %s ===\033[0m\n' "$1"; }
ask() {
  printf "\033[33mQ: '%s'\033[0m\n" "$1"
  local body out
  body=$("$PY" -c 'import json,sys; print(json.dumps({"question": sys.argv[1]}))' "$1")
  out=$(curl -s -m 60 -w '\n%{http_code}' -X POST "$BASE_URL/ask" -H 'Content-Type: application/json' -d "$body")
  echo "HTTP ${out##*$'\n'}"
  printf '%s' "${out%$'\n'*}" | pretty
}

step "1. Health check"
curl -s -m 10 "$BASE_URL/health" | pretty

step "2. Straightforward question"
ask "How much paternity leave do I get?"

step "3. Multi-document question with arithmetic (Q12)"
ask "The company paid NGN 300,000 for my certification. If I resign 8 months after finishing it, what do I owe, and what happens to my unused annual leave?"

step "4. Refusal: not covered by the policies (Q14)"
ask "Can I bring my dog to the office?"

step "5. Validation error: whitespace-only question -> 422"
ask "   "
