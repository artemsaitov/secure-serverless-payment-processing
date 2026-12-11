#!/usr/bin/env bash
set -euo pipefail
python -m compileall -q src tests
python -m pytest -q
cfn-lint infra/bootstrap.yaml infra/payment-service.yaml
checkov -f infra/bootstrap.yaml --quiet
checkov -f infra/payment-service.yaml --quiet
