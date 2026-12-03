# FinSight AI - Makefile
# Usage: make <target>
# Key targets: check, ci, test, format, config-check

COVERAGE_MIN ?= 50

.PHONY: help install install-dev install-hooks format lint typecheck imports vulture secrets pre-commit check ci test test-unit test-integration test-golden test-contract test-architecture test-switches test-security arch-test ratchet coverage coverage-html config-check docs-check migrate migration docker-up docker-down infra-synth infra-test lambda-build docker-build clean update-deps coverage-domain coverage-application coverage-packages coverage-diff web-typecheck web-lint web-test web-build web-api-check web-verify web-snapshots web-a11y sizes

# Default target
help:
	@echo "FinSight AI - Development Commands"
	@echo ""
	@echo "Setup:"
	@echo "  install        - Install production dependencies"
	@echo "  install-dev    - Install dev dependencies"
	@echo "  install-hooks  - Install pre-commit hooks"
	@echo ""
	@echo "Quality Gates (run all):"
	@echo "  check          - Run every gate once (lint + typecheck + imports + vulture + secrets + tests + security)"
	@echo "  ci             - CI pipeline (lint + typecheck + imports + vulture + secrets + coverage incl. security)"
	@echo "  preflight      - Fast loop (lint + typecheck + imports + arch-test + unit tests)"
	@echo "  pre-commit     - Run pre-commit on all files"
	@echo ""
	@echo "Individual Checks:"
	@echo "  format         - Auto-format and auto-fix src and tests"
	@echo "  lint           - Run ruff (lint + format check)"
	@echo "  typecheck      - Run mypy --strict"
	@echo "  imports        - Run import-linter"
	@echo "  vulture        - Run dead code detection"
	@echo "  secrets        - Run detect-secrets"
	@echo "  config-check   - Validate every config profile through the loader"
	@echo "  docs-check     - Verify every relative Markdown link resolves"
	@echo "  arch-test      - Run architecture invariant tests"
	@echo "  ratchet        - Regenerate standards_report.md (UPDATE_STANDARDS_REPORT=1)"
	@echo ""
	@echo "Tests:"
	@echo "  test           - Run all tests (unit + contract + architecture + switches)"
	@echo "  test-unit      - Run unit tests only"
	@echo "  test-integration - Run integration tests only"
	@echo "  test-golden    - Run golden set tests"
	@echo "  test-contract  - Run contract tests"
	@echo "  test-architecture - Run architecture invariant tests"
	@echo "  test-switches  - Run switch path tests"
	@echo "  test-security  - Run security tests (isolation, permissions, cache keys, evidence, PII)"
	@echo ""
	@echo "Database:"
	@echo "  docker-up      - Start the local test stack (Postgres, LocalStack, Redis, OTel)"
	@echo "  docker-down    - Stop the local test stack and delete its volumes"
	@echo "  migrate        - Apply all migrations (alembic upgrade head)"
	@echo "  migration      - Create a migration (make migration m=\"message\")"
	@echo ""
	@echo "Packaging and infrastructure:"
	@echo "  lambda-build   - Build the Lambda zip package and checksum"
	@echo "  docker-build   - Build the application container image"
	@echo "  infra-synth    - Synthesize every CDK stack (non-deploying)"
	@echo "  infra-test     - Run the CDK smoke tests"
	@echo "  web-typecheck - Run the web type checker"
	@echo "  web-lint     - Run the web ESLint checks"
	@echo "  web-test     - Run the web tests"
	@echo "  web-build    - Build the web application"
	@echo "  web-api-check- Check the generated web API client against OpenAPI"
	@echo "  web-snapshots - Re-capture the approved UI snapshots (Playwright)"
	@echo "  web-a11y     - Run the accessibility gate: axe + keyboard walkthrough (Playwright)"
	@echo "  web-verify   - Run all web quality checks"
	@echo "  coverage       - Generate coverage report and enforce the floor (COVERAGE_MIN, default 24)"
	@echo "  coverage-html  - Generate HTML coverage report"
	@echo ""
	@echo "Maintenance:"
	@echo "  clean          - Remove build artifacts"
	@echo "  update-deps    - Update dependencies to latest allowed versions"
	@echo "  sizes          - Report files and functions exceeding size limits"

# ============================================================
# Installation
# ============================================================
install:
	uv sync --frozen

install-dev:
	uv sync --frozen --all-extras

install-hooks:
	uv run pre-commit install
	uv run pre-commit install --hook-type commit-msg

# ============================================================
# Quality Gates
# ============================================================
check: lint typecheck imports vulture secrets test test-security
	@echo "✓ All quality checks passed"

# Fast pre-flight loop (lint + typecheck + imports + arch-test + unit tests)
# Excludes: vulture, secrets, integration, contract, switches, security, coverage
preflight: lint typecheck imports arch-test test-unit bootstrap-check
	@echo "✓ Pre-flight checks passed"

# Advanced quality gates (issue #80)
property-tests:
	uv run pytest tests/property -v --tb=short -m "property"

mutation:
	uv run mutmut run

mutation-report:
	uv run mutmut results

security-scan:
	uv run bandit -r src/finsight -c pyproject.toml
	uv run pre-commit run detect-secrets --all-files
	uv run --with pip-audit==2.10.1 pip-audit --local --skip-editable --progress-spinner off
ci: lint typecheck imports vulture secrets coverage
	@echo "✓ CI pipeline passed"

format:
	uv run ruff format src tests
	uv run ruff check --fix src tests

lint:
	uv run ruff check src tests --exit-non-zero-on-fix
	uv run ruff format --check src tests

typecheck:
	uv run mypy src --strict --show-error-codes

imports:
	uv run lint-imports --verbose

vulture:
	uv run vulture src/finsight --min-confidence=80

secrets:
	uv run pre-commit run detect-secrets --all-files  # pragma: allowlist secret

pre-commit:
	uv run pre-commit run --all-files

config-check:
	uv run python scripts/check_config.py

.PHONY: bootstrap-check local-bootstrap-check local-bootstrap-parity bootstrap-parity check-bootstrap-parity
bootstrap-check local-bootstrap-check local-bootstrap-parity bootstrap-parity check-bootstrap-parity:
	uv run python scripts/check_local_bootstrap_parity.py
docs-check:
	uv run python scripts/check_links.py

openapi-check:
	ENVIRONMENT=test uv run python scripts/check_openapi.py

# ============================================================
# Packaging and Infrastructure
# ============================================================
infra-synth:
	cd infra/cdk && CDK_OUTDIR=cdk.out JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION=1 uv run --no-project --with-requirements requirements.txt python -m app.app

infra-test:
	cd infra/cdk && JSII_SILENCE_WARNING_UNTESTED_NODE_VERSION=1 uv run --no-project --with-requirements requirements.txt python -m pytest tests -q

lambda-build:
	uv run python scripts/build_lambda.py --output dist/lambda

docker-build:
	docker build -t finsight-ai:local .

# ============================================================
# Architecture Tests
# ============================================================
arch-test:
	uv run pytest tests/architecture -v --tb=short

# make ratchet target command (issue #220):
# UPDATE_STANDARDS_REPORT=1 pytest tests/architecture/test_standards_checklist.py -v
ratchet:
	UPDATE_STANDARDS_REPORT=1 uv run pytest tests/architecture/test_standards_checklist.py -v

# ============================================================
# Test Suite
# ============================================================
test: test-unit test-contract test-architecture test-switches
	@echo "✓ All test suites passed"

test-unit:
	uv run pytest tests/unit -v --tb=short -m "unit"

test-integration:
	ENVIRONMENT=test uv run pytest tests/integration -v --tb=short -m "integration"

test-golden:
	uv run python scripts/run_golden_ci.py

test-golden-harness:
	uv run pytest tests/golden -v --tb=short -m "golden"

test-performance:
	uv run pytest tests/performance -v --tb=short -m "performance"

test-load:
	uv run pytest tests/load -v --tb=short -m "performance or load or perf or benchmark"

test-contract:
	uv run pytest tests/contract -v --tb=short -m "contract"

test-architecture:
	uv run pytest tests/architecture -v --tb=short -m "architecture"

test-switches:
	uv run pytest tests/unit/switches -v --tb=short -m "switch"

test-security:
	uv run pytest tests/security -v --tb=short -m "security"

# ============================================================
# Database
# ============================================================
migrate:
	uv run alembic upgrade head

migration:
	@test -n "$(m)" || (echo "Usage: make migration m=\"describe the change\"" && exit 1)
	uv run alembic revision -m "$(m)"

docker-up:
	docker compose -f docker-compose.test.yml up -d --wait

docker-down:
	docker compose -f docker-compose.test.yml down -v

# ============================================================
# Coverage
# ============================================================
coverage:
	uv run pytest tests/unit tests/contract tests/architecture tests/security \
		--cov=src/finsight --cov-report=term-missing --cov-report=xml \
		--cov-fail-under=$(COVERAGE_MIN)

coverage-html:
	uv run pytest tests/unit tests/contract tests/architecture tests/security \
		--cov=src/finsight --cov-report=html

# Ratchets for high-risk packages and changed lines.
DIFF_COVERAGE_BASE ?= origin/main
DOMAIN_COVERAGE_MIN ?= 65
APPLICATION_COVERAGE_MIN ?= 29

coverage-domain:
	uv run pytest tests/unit tests/contract tests/architecture tests/security \
		--cov=src/finsight/domain --cov-report=term-missing \
		--cov-fail-under=$(DOMAIN_COVERAGE_MIN)

coverage-application:
	uv run pytest tests/unit tests/contract tests/architecture tests/security \
		--cov=src/finsight/application --cov-report=term-missing \
		--cov-fail-under=$(APPLICATION_COVERAGE_MIN)

coverage-packages: coverage-domain coverage-application

coverage-diff:
	uv run diff-cover coverage.xml --compare-branch=$(DIFF_COVERAGE_BASE) \
		--fail-under=85 \
		--include="src/finsight/domain/*" --include="src/finsight/application/*"

# ============================================================
# Maintenance
# ============================================================
clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml
	rm -rf dist build infra/cdk/cdk.out
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete

update-deps:
	uv lock --upgrade
	uv sync --all-extras


# ============================================================
# Web frontend
# ============================================================
web-typecheck:
		cd web && npm run typecheck

web-lint:
		cd web && npm run lint

web-test:
		cd web && npm run test

web-build:
		cd web && BACKEND_API_URL=http://127.0.0.1:8000 COGNITO_REGION=us-east-1 COGNITO_USER_POOL_ID=us-east-1_test COGNITO_CLIENT_ID=testclient SESSION_COOKIE_SECURE=false npm run build

web-api-check:
		cd web && npm run api:check

web-snapshots:
		cd web && npm run test:snapshots

web-a11y:
		cd web && npm run test:a11y

web-verify: web-api-check web-typecheck web-lint web-test web-build
	@echo "✓ Web quality checks passed"

# ============================================================
# Size report
# ============================================================
sizes:
	uv run python tests/support/size_report.py
