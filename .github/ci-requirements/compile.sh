#!/usr/bin/env bash
# #4197: rebuilds the hashed requirement files the workflows install from.
#
#   python3 -m venv /tmp/pt && /tmp/pt/bin/pip install pip-tools
#   PYTHON=/tmp/pt/bin/python .github/ci-requirements/compile.sh
#
# Each ci-*.in is the human list (versions pinned where the project pins them);
# ci-*.txt is what pip-compile resolved, with every file hash of every version
# (`--generate-hashes` lists the wheels of all Pythons and platforms, so one file
# serves 3.12 and 3.13). The workflows install them with `pip install --require-hashes -r`.
# An upgrade is a decision: edit the .in, run this, commit both.
set -euo pipefail
cd "$(dirname "$0")/../.."
PY="${PYTHON:-python3}"
for in_file in .github/ci-requirements/*.in; do
  "$PY" -m piptools compile --quiet --generate-hashes --allow-unsafe --strip-extras \
    --output-file "${in_file%.in}.txt" "$in_file"
done
