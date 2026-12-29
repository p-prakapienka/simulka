#!/usr/bin/env bash
# All automatic checks for one task, in one go.
#   .agents/scripts/verify.sh path/to/python3.7 [base commit, default HEAD]
# Ends with "VERIFY: PASS" or "VERIFY: FAIL". It does not say whether the mod works in the real game.
set -u
PY37=${1:?give the path to a Python 3.7}; BASE=${2:-HEAD}
cd "$(dirname "$0")/../.." || exit 1
OUT=$(mktemp -d); trap 'rm -rf "$OUT"' EXIT
bad=0
say() { printf '\n== %s\n' "$1"; }

python3 -m unittest discover -s tests >"$OUT/new.log" 2>&1 & a=$!
"$PY37" -m unittest discover -s tests >"$OUT/37.log" 2>&1 & b=$!
mkdir "$OUT/old"
git archive "$BASE" | tar -x -C "$OUT/old" && rm -rf "$OUT/old/tests" && cp -r tests "$OUT/old/tests"
(cd "$OUT/old" && python3 -m unittest discover -s tests >"$OUT/old.log" 2>&1) & c=$!
wait $a; ra=$?; wait $b; rb=$?; wait $c

say "Tests, this computer's Python"; tail -n 3 "$OUT/new.log"
[ $ra = 0 ] || { bad=1; grep -E '^(FAIL|ERROR):' "$OUT/new.log"; }
say "Tests, Python 3.7 (the game's)"; tail -n 3 "$OUT/37.log"
[ $rb = 0 ] || { bad=1; grep -E '^(FAIL|ERROR):' "$OUT/37.log"; }

say "Today's tests on the code of $BASE (tests for new behaviour must be listed here)"
grep -E '^(FAIL|ERROR):' "$OUT/old.log" || echo "none: no test notices this change"

say "English and Russian texts"
mkdir "$OUT/data"
SIMULKA_MOD_DIR="$OUT/data" python3 - <<'P' || bad=1
import re, string, sys
sys.path.insert(0, "mod")
from simulka import texts
def fields(v): return {f[1] for f in string.Formatter().parse(v) if f[1]}
wrong = ["only in one language: " + k for k in sorted(set(texts.EN) ^ set(texts.RU))]
for k in sorted(set(texts.EN) & set(texts.RU)):
    en, ru = texts.EN[k], texts.RU[k]
    if isinstance(en, str) and isinstance(ru, str) and fields(en) != fields(ru):
        wrong.append("different placeholders: %s %s / %s" % (k, sorted(fields(en)), sorted(fields(ru))))
print("\n".join(wrong) or "same keys and placeholders"); sys.exit(bool(wrong))
P

say "Version"
new=$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' mod/simulka/version.py)
old=$(git show "$BASE:mod/simulka/version.py" | sed -n 's/^VERSION = "\(.*\)"$/\1/p')
echo "$BASE: $old, now: $new"
if ! git diff --quiet "$BASE" -- mod ui && [ "$new" = "$old" ]; then echo "the mod changed, but its version didn't"; bad=1; fi

say "Player download"
if python3 tools/build_mod.py --py37 "$PY37" >"$OUT/build.log" 2>&1; then python3 -m zipfile -l "dist/Simulka_v$new.zip"
else bad=1; tail -n 15 "$OUT/build.log"; fi

echo; [ $bad = 0 ] && echo "VERIFY: PASS" || echo "VERIFY: FAIL"; exit $bad
