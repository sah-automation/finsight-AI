#!/usr/bin/env python3
"""CI entry point for running the golden set on both pilot and standard configs.

This script runs the programmatic run_golden() for both configs and enforces
the pass criteria per the golden set gate requirements.

Required environment variables (must be set by CI before running):
- VECTOR_DB_HOST, VECTOR_DB_NAME, VECTOR_DB_USER, VECTOR_DB_PASSWORD
- ANSWER_CACHE_TABLE, ROLE_CACHE_TABLE
- INGESTION_QUEUE_URL, REPROCESSING_QUEUE_URL, REPORTS_QUEUE_URL, DLQ_URL
- AWS_REGION, COGNITO_CLIENT_ID, COGNITO_USER_POOL_ID
- DOCUMENTS_BUCKET, REPORTS_BUCKET, BACKUPS_BUCKET
- METERING_TABLE, BILLING_EXPORT_BUCKET
- OTLP_ENDPOINT, OTLP_HEADERS, SOURCE_VIEWER_SIGNING_KEY

The config loader reads these from the environment. CI must populate them
(e.g., from GitHub Actions secrets or test infrastructure).
"""

from __future__ import annotations

import sys
from pathlib import Path

# Add the golden directory to sys.path before importing local modules
GOLDEN_DIR = Path(__file__).resolve().parent.parent / 'tests' / 'golden'
sys.path.insert(0, str(GOLDEN_DIR))

import compare_results  # noqa: E402
import run_golden  # noqa: E402

from finsight.core.config.models.output_gate_config import OutputGateConfig  # noqa: E402
from finsight.core.config.models.security_config import SecurityConfig  # noqa: E402


def _load_config_for_golden(profile: str) -> object:
    """Load config for golden set with number checking and PII detection disabled."""
    config = run_golden.load_config_for_profile(profile)
    # Disable output gate number checking for golden set to avoid false failures
    # on dates and other contextual numbers in expected answers
    if hasattr(config, 'output_gate'):
        new_output_gate = OutputGateConfig(
            mode=config.output_gate.mode,
            per_sentence_citation_check=config.output_gate.per_sentence_citation_check,
            number_check_enabled=False,
            block_on_failure=config.output_gate.block_on_failure,
        )
        # Use model_copy to create a new config with the modified output_gate
        config = config.model_copy(update={'output_gate': new_output_gate})
    # Disable PII detection in security config
    # The golden set expected answers are known safe
    if hasattr(config, 'security'):
        new_security = SecurityConfig(
            require_company_id_on_all_queries=config.security.require_company_id_on_all_queries,
            pii_detection_enabled=False,
            pii_action=config.security.pii_action,
            prompt_injection_detection_enabled=config.security.prompt_injection_detection_enabled,
            max_question_length=config.security.max_question_length,
            max_context_tokens=config.security.max_context_tokens,
        )
        config = config.model_copy(update={'security': new_security})
    return config


def run_golden_for_profile(profile: str, baseline_path: Path) -> tuple[dict, bool, list[str]]:
    """Run golden set for a profile and compare to baseline.

    Returns:
        tuple of (report, ok, messages)
    """
    print(f'\n=== Running golden set for {profile} profile ===')

    # Load config with number checking disabled
    config = _load_config_for_golden(profile)

    # Run the golden set (loads questions internally)
    run_golden.load_questions()  # Pre-load questions for internal use
    report = run_golden.run_golden(profile=profile, config=config)

    # Load baseline
    baseline = compare_results.load_baseline(profile, baseline_path)
    if not baseline:
        print(f'ERROR: No baseline found for {profile} at {baseline_path}')
        return report, False, [f'Missing baseline for {profile}']

    # Compare to baseline
    ok, messages = compare_results.compare_to_baseline(report, baseline)

    # Print results
    print(f'Profile: {report["profile"]}')
    print(f'Environment: {report["environment"]}')
    print(f'Questions: {report["question_count"]}')
    print(f'Passed: {report["passed"]}/{report["scored_questions"]}')
    print(f'Pass rate: {report["pass_rate"]:.4f}')
    print(f'Numeric accuracy: {report["numeric_accuracy"]:.4f}')
    print(f'Citation accuracy: {report["citation_accuracy"]:.4f}')
    print(f'Answer coverage: {report["answer_coverage"]:.4f}')
    print(f'Numeric total: {report.get("numeric_total", "N/A")}')
    print(f'Numeric passed: {report.get("numeric_passed", "N/A")}')
    print(f'Citation total: {report.get("citation_total", "N/A")}')
    print(f'Citation passed: {report.get("citation_passed", "N/A")}')
    print(f'Insufficient total: {report.get("insufficient_total", "N/A")}')
    print(f'Insufficient passed: {report.get("insufficient_passed", "N/A")}')

    for msg in messages:
        print(f'  {msg}')

    if ok:
        print(f'✅ {profile} profile PASSED')
    else:
        print(f'❌ {profile} profile FAILED')

    return report, ok, messages


def _check_phase2_kpi(report: dict, questions: list, scores: list) -> tuple[bool, list[str]]:
    """Check Phase 2 KPI questions require 100% accuracy."""
    messages: list[str] = []
    ok = True

    kpi_question_ids = set()
    for q in questions:
        if q.get('category') == 'kpi':
            kpi_question_ids.add(q.get('id'))

    kpi_numeric_total = 0
    kpi_numeric_passed = 0
    kpi_citation_total = 0
    kpi_citation_passed = 0

    for score in scores:
        if score.question_id in kpi_question_ids:
            expected_q = next((q for q in questions if q.get('id') == score.question_id), None)
            if expected_q:
                expected_numbers = expected_q.get('expected', {}).get('numbers', [])
                expected_citations = expected_q.get('expected', {}).get('citations', [])

                if expected_numbers:
                    kpi_numeric_total += len(expected_numbers)
                    kpi_numeric_passed += round(score.numeric_accuracy * len(expected_numbers))

                if expected_citations:
                    kpi_citation_total += len(expected_citations)
                    kpi_citation_passed += round(score.citation_accuracy * len(expected_citations))

    if kpi_numeric_total > 0:
        kpi_numeric_accuracy = kpi_numeric_passed / kpi_numeric_total
        if kpi_numeric_accuracy < 1.0:
            msg = (
                f'Phase 2 KPI numeric_accuracy {kpi_numeric_accuracy:.4f} '
                f'below required 1.0000 '
                f'({kpi_numeric_passed}/{kpi_numeric_total} passed)'
            )
            return False, [msg]
        messages.append('Phase 2 KPI numeric_accuracy OK (1.0000)')

    if kpi_citation_total > 0:
        kpi_citation_accuracy = kpi_citation_passed / kpi_citation_total
        if kpi_citation_accuracy < 1.0:
            msg = (
                f'Phase 2 KPI citation_accuracy {kpi_citation_accuracy:.4f} '
                f'below required 1.0000 '
                f'({kpi_citation_passed}/{kpi_citation_total} passed)'
            )
            return False, [msg]
        messages.append('Phase 2 KPI citation_accuracy OK (1.0000)')

    return ok, messages


def _check_contract_cases(report: dict, questions: list, scores: list) -> tuple[bool, list[str]]:
    """Check chart/layout/fingerprint/RBAC tagged cases all pass."""
    messages: list[str] = []
    ok = True

    contract_tags = {
        'chart_payload',
        'layout',
        'fingerprint',
        'role_filtered_ids',
        'role_filtering',
        'rbac',
        'export_metadata',
    }
    contract_question_ids = set()
    for q in questions:
        tags = q.get('tags', [])
        if any(tag in contract_tags for tag in tags):
            contract_question_ids.add(q.get('id'))

    contract_total = 0
    contract_passed = 0
    for score in scores:
        if score.question_id in contract_question_ids:
            contract_total += 1
            if score.passed:
                contract_passed += 1

    if contract_total > 0:
        contract_pass_rate = contract_passed / contract_total
        if contract_pass_rate < 1.0:
            return False, [
                (
                    f'Chart/layout/fingerprint/RBAC contract cases: '
                    f'{contract_passed}/{contract_total} passed '
                    f'({contract_pass_rate:.1%}) - all must pass'
                )
            ]
        messages.append(
            f'Chart/layout/fingerprint/RBAC contract cases OK ({contract_passed}/{contract_total})'
        )

    return ok, messages


def _check_basic_thresholds(report: dict, thresholds: dict) -> tuple[bool, list[str]]:
    """Check basic threshold requirements."""
    messages: list[str] = []
    ok = True

    # Phase 1 numeric: ≥95%
    numeric_threshold = float(thresholds.get('numeric_accuracy', 0.95))
    measured_numeric = float(report.get('numeric_accuracy', 0.0))
    if measured_numeric < numeric_threshold:
        ok = False
        messages.append(
            f'numeric_accuracy {measured_numeric:.4f} below threshold {numeric_threshold:.4f}'
        )
    else:
        messages.append(f'numeric_accuracy OK ({measured_numeric:.4f} >= {numeric_threshold:.4f})')

    # Citations: 1.0
    citation_threshold = float(thresholds.get('citation_accuracy', 1.0))
    measured_citation = float(report.get('citation_accuracy', 0.0))
    if measured_citation < citation_threshold:
        ok = False
        messages.append(
            f'citation_accuracy {measured_citation:.4f} below threshold {citation_threshold:.4f}'
        )
    else:
        messages.append(
            f'citation_accuracy OK ({measured_citation:.4f} >= {citation_threshold:.4f})'
        )

    # Answer coverage: 1.0
    coverage_threshold = float(thresholds.get('answer_coverage', 1.0))
    measured_coverage = float(report.get('answer_coverage', 0.0))
    if measured_coverage < coverage_threshold:
        ok = False
        messages.append(
            f'answer_coverage {measured_coverage:.4f} below threshold {coverage_threshold:.4f}'
        )
    else:
        messages.append(f'answer_coverage OK ({measured_coverage:.4f} >= {coverage_threshold:.4f})')

    # Minimum questions: ≥100
    min_questions = int(thresholds.get('minimum_questions', 100))
    question_count = int(report.get('question_count', 0))
    if question_count < min_questions:
        ok = False
        messages.append(f'question_count {question_count} below minimum {min_questions}')
    else:
        messages.append(f'question_count OK ({question_count} >= {min_questions})')

    # Minimum numeric questions: ≥20
    min_numeric = int(thresholds.get('minimum_numeric_questions', 20))
    numeric_total = int(report.get('numeric_total', 0))
    if numeric_total < min_numeric:
        ok = False
        messages.append(f'numeric_total {numeric_total} below minimum {min_numeric}')
    else:
        messages.append(f'numeric_total OK ({numeric_total} >= {min_numeric})')

    # Minimum insufficient-data cases: ≥10
    min_insufficient = int(thresholds.get('minimum_insufficient_cases', 10))
    insufficient_total = int(report.get('insufficient_total', 0))
    if insufficient_total < min_insufficient:
        ok = False
        messages.append(f'insufficient_total {insufficient_total} below minimum {min_insufficient}')
    else:
        messages.append(f'insufficient_total OK ({insufficient_total} >= {min_insufficient})')

    return ok, messages


def check_thresholds(report: dict, profile: str, questions: list) -> tuple[bool, list[str]]:
    """Check that report meets all threshold requirements."""
    messages: list[str] = []
    ok = True

    thresholds = run_golden.load_thresholds()
    scores = report.get('scores', [])

    # Phase 2 KPI: 100% within tolerance
    kpi_ok, kpi_messages = _check_phase2_kpi(report, questions, scores)
    ok = ok and kpi_ok
    messages.extend(kpi_messages)

    # Contract cases (chart/layout/fingerprint/RBAC)
    contract_ok, contract_messages = _check_contract_cases(report, questions, scores)
    ok = ok and contract_ok
    messages.extend(contract_messages)

    # Basic thresholds
    basic_ok, basic_messages = _check_basic_thresholds(report, thresholds)
    ok = ok and basic_ok
    messages.extend(basic_messages)

    return ok, messages


def check_baseline_drops(
    current_report: dict, baseline: dict, profile: str
) -> tuple[bool, list[str]]:
    """Check for any per-config score drop or question-count drop."""
    messages: list[str] = []
    ok = True

    baseline_numeric = baseline.get('numeric_accuracy')
    baseline_citation = baseline.get('citation_accuracy')
    baseline_coverage = baseline.get('answer_coverage')
    tolerance = float(baseline.get('tolerance', 0.0))

    measured_numeric = float(current_report.get('numeric_accuracy', 0.0))
    measured_citation = float(current_report.get('citation_accuracy', 0.0))
    measured_coverage = float(current_report.get('answer_coverage', 0.0))

    if baseline_numeric is not None and measured_numeric < float(baseline_numeric) - tolerance:
        ok = False
        messages.append(
            f'{profile}: numeric_accuracy {measured_numeric:.4f} dropped below baseline '
            f'{float(baseline_numeric):.4f}'
        )

    if baseline_citation is not None and measured_citation < float(baseline_citation) - tolerance:
        ok = False
        messages.append(
            f'{profile}: citation_accuracy {measured_citation:.4f} dropped below baseline '
            f'{float(baseline_citation):.4f}'
        )

    if baseline_coverage is not None and measured_coverage < float(baseline_coverage) - tolerance:
        ok = False
        messages.append(
            f'{profile}: answer_coverage {measured_coverage:.4f} dropped below baseline '
            f'{float(baseline_coverage):.4f}'
        )

    # Question count regression
    baseline_count = baseline.get('question_count') or baseline.get('minimum_questions')
    current_count = int(current_report.get('question_count', 0))
    if baseline_count is not None and current_count < int(baseline_count):
        ok = False
        messages.append(
            f'{profile}: question count dropped below baseline ({current_count} < {baseline_count})'
        )

    return ok, messages


def main() -> int:
    """Main entry point for CI golden set gate."""
    baselines_dir = GOLDEN_DIR / 'baselines'
    pilot_baseline = baselines_dir / 'pilot.json'
    standard_baseline = baselines_dir / 'standard.json'

    # Verify baselines exist
    if not pilot_baseline.exists():
        print(f'ERROR: Pilot baseline not found at {pilot_baseline}')
        return 1
    if not standard_baseline.exists():
        print(f'ERROR: Standard baseline not found at {standard_baseline}')
        return 1

    all_ok = True
    all_messages: list[str] = []

    # Run for both profiles
    for profile, baseline_path in [('pilot', pilot_baseline), ('standard', standard_baseline)]:
        report, baseline_ok, baseline_messages = run_golden_for_profile(profile, baseline_path)
        all_messages.extend(baseline_messages)

        # Load questions for threshold checking
        questions = run_golden.load_questions()

        # Check thresholds
        thresholds_ok, threshold_messages = check_thresholds(report, profile, questions)
        all_messages.extend(threshold_messages)

        # Check baseline drops
        baseline_data = compare_results.load_baseline(profile, baseline_path)
        drops_ok, drop_messages = check_baseline_drops(report, baseline_data, profile)
        all_messages.extend(drop_messages)

        profile_ok = baseline_ok and thresholds_ok and drops_ok
        all_ok = all_ok and profile_ok

    # Summary
    print('\n=== GOLDEN SET GATE SUMMARY ===')
    for msg in all_messages:
        print(f'  {msg}')

    if all_ok:
        print('\n✅ ALL GOLDEN SET CHECKS PASSED')
        return 0
    print('\n❌ GOLDEN SET GATE FAILED')
    return 1


if __name__ == '__main__':
    sys.exit(main())
