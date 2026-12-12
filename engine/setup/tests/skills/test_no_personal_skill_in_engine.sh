#!/usr/bin/env bash
# No company/personal-named skill may live in the public engine tree.
# Names are checked against publish/deny-term-hashes.txt, so this file never
# spells the terms it blocks.
set -uo pipefail
NP="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
hit="$(python3 - "$NP" <<'PY'
import importlib.util, os, sys
np = sys.argv[1]
spec = importlib.util.spec_from_file_location("scan", os.path.join(np, "publish", "np-publish-scan.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
hashes = mod.load_deny_hashes(mod.DENY_HASHES)
print(" ".join(n for n in sorted(os.listdir(os.path.join(np, "skills"))) if mod._deny_hits(n, hashes)))
PY
)"
[[ -z "$hit" ]] && echo "PASS test_no_personal_skill_in_engine" || { echo "FAIL: personal-named skill in engine: $hit"; exit 1; }
