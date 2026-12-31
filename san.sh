#!/usr/bin/env bash
# Sanitise one customer statement before it reaches an LLM. Run this yourself.
#   ./san.sh CUSTOMER_A data/customers/CUSTOMER_A/raw/statement.pdf
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec .venv/bin/python sanitise.py "$@"
