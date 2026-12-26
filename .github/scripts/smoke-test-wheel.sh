#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026-present SPDX contributors
# SPDX-FileType: SOURCE
# SPDX-License-Identifier: Apache-2.0
#
# Smoke test the built wheel as a user would get it.
#
# Usage: smoke-test-wheel.sh DIST_DIR
#
# Installs the one wheel in DIST_DIR into a clean virtual environment and runs
# the command from outside the source tree, so that a module or a data file
# missing from the wheel fails here and is not hidden by the checkout.

set -euo pipefail
shopt -s nullglob

if [ "$#" -ne 1 ]; then
  echo "usage: $0 DIST_DIR" >&2
  exit 2
fi
dist_dir=$(cd "$1" && pwd)
source_dir=$(cd "$(dirname "$0")/../.." && pwd)
data_dir="${source_dir}/tests/data"

fail() {
  echo "::error::$*" >&2
  exit 1
}

wheels=("${dist_dir}"/*.whl)
if [ "${#wheels[@]}" -ne 1 ]; then
  fail "expected one wheel in ${dist_dir}, found ${#wheels[@]}"
fi

work=$(mktemp -d)
trap 'rm -rf "${work}"' EXIT
python -m venv "${work}/venv"
venv_bin="${work}/venv/bin"
if [ ! -d "${venv_bin}" ]; then
  venv_bin="${work}/venv/Scripts" # Windows
fi
"${venv_bin}/python" -m pip install --quiet --disable-pip-version-check \
  "${wheels[0]}"
cd "${work}"

# expect_exit CODE ARGS...: run sbomcheck and compare its exit code.
expect_exit() {
  local expected=$1 code=0
  shift
  "${venv_bin}/sbomcheck" "$@" > out.txt 2> err.txt || code=$?
  if [ "${code}" -ne "${expected}" ]; then
    cat out.txt err.txt >&2
    fail "'sbomcheck $*': expected exit ${expected}, got ${code}"
  fi
}

# Import every module, also those that the commands below do not reach.
"${venv_bin}/python" - <<'PYTHON' || fail "a module cannot be imported"
import importlib
import pkgutil

import ntia_conformance_checker as package

for module in pkgutil.walk_packages(package.__path__, package.__name__ + "."):
    importlib.import_module(module.name)
PYTHON

# Every rule file of the source, but for the "_" templates, is in the wheel.
rule_files=("${source_dir}"/ntia_conformance_checker/rules/[!_]*.yaml)
"${venv_bin}/python" - "${#rule_files[@]}" <<'PYTHON' || fail "rule files missing"
import sys

from ntia_conformance_checker.registry import spec_ids

if len(spec_ids()) != int(sys.argv[1]):
    sys.exit(f"expected {sys.argv[1]} standards, found {spec_ids()}")
PYTHON

spdx2="${data_dir}/no_elements_missing/SPDXJSONExample-v2.3.spdx.json"
spdx3="${data_dir}/spdx3/no_elements_missing.json"
no_supplier="${data_dir}/missing_supplier_name/SPDXJSONExample-v2.3.spdx.json"

expect_exit 0 --version
expect_exit 0 "${spdx2}"
expect_exit 0 --sbom-spec spdx3 "${spdx3}"
expect_exit 1 "${no_supplier}"
expect_exit 1 --comply bsi "${spdx2}"
expect_exit 1 "${work}/nonexistent.json"
expect_exit 0 --output html "${spdx2}"
expect_exit 0 --output json "${spdx2}"
"${venv_bin}/python" -m json.tool out.txt > /dev/null ||
  fail "'--output json' does not write valid JSON"

echo "Smoke test passed: ${wheels[0]##*/}"
