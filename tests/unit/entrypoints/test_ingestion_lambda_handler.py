"""Unit tests for the ingestion Lambda handler (worker.py)."""

from __future__ import annotations

import inspect
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from finsight.entrypoints.ingestion._worker_failure import (
    _should_mark_failed,
    is_permanent_failure,
    mark_version_failed,
)
from finsight.entrypoints.ingestion.worker import (
    _extract_step_name,
    _handle_error,
    _resolve_step_key,
    handler,
)


def _noop_container() -> object:
    return object()


class TestExtractStepName:
    """Tests for _extract_step_name function."""

    def test_extracts_step_from_new_payload_format(self) -> None:
        """Test extraction from new payload format with step and state."""
        event = {
            'step': 'ReadRoute',
            'state': {'company_id': 'test-company', 'document_id': 'test-doc'},
        }
        step_name = _extract_step_name(event)
        assert step_name == 'ReadRoute'
        # Verify state was merged into event
        assert event['company_id'] == 'test-company'
        assert event['document_id'] == 'test-doc'

    def test_extracts_step_as_string(self) -> None:
        event = {'step': 123, 'state': {'company_id': 'test-company'}}
        assert _extract_step_name(event) == '123'

    def test_chained_state_step_does_not_overwrite_injected_step(self) -> None:
        """A previous step's result carries its own ``step`` field (issue #513)."""
        event = {
            'step': 'Chunk',
            'state': {
                'step': 'read',
                'company_id': 'test-company',
                'document_id': 'test-doc',
                'version_id': 'test-version',
            },
        }

        assert _extract_step_name(event) == 'Chunk'
        assert event['step'] == 'Chunk'
        assert event['version_id'] == 'test-version'

    def test_raises_when_step_missing(self) -> None:
        event = {'state': {'company_id': 'test-company', 'document_id': 'test-doc'}}
        with pytest.raises(ValueError, match='Step name not found in event'):
            _extract_step_name(event)

    def test_raises_when_event_empty(self) -> None:
        event = {}
        with pytest.raises(ValueError, match='Step name not found in event'):
            _extract_step_name(event)

    def test_handles_state_not_dict(self) -> None:
        """Test that non-dict state is handled gracefully."""
        event = {'step': 'ReadRoute', 'state': 'not a dict'}
        step_name = _extract_step_name(event)
        assert step_name == 'ReadRoute'
        # Event should not be modified since state is not a dict
        assert 'company_id' not in event


class TestResolveStepKey:
    """Tests for _resolve_step_key function."""

    def test_maps_known_steps(self) -> None:
        assert _resolve_step_key('Scan') == 'scan'
        assert _resolve_step_key('ReadRoute') == 'read'
        assert _resolve_step_key('Chunk') == 'chunk'
        assert _resolve_step_key('Delta') == 'delta'
        assert _resolve_step_key('Embed') == 'embed'
        assert _resolve_step_key('SaveCommit') == 'save'
        assert _resolve_step_key('CascadeCacheClear') == 'cascade'
        assert _resolve_step_key('Completion') == 'cache'

    def test_falls_back_to_lowercase_for_unknown(self) -> None:
        assert _resolve_step_key('UnknownStep') == 'unknownstep'
        assert _resolve_step_key('CustomTask') == 'customtask'


class TestHandleError:
    """Tests for _handle_error function."""

    def test_raises_so_step_functions_catches_failure(self) -> None:
        exc = ValueError('test error')
        with pytest.raises(ValueError, match='test error'):
            _handle_error(_noop_container, exc, {'company_id': 'c1', 'version_id': 'v1'})

    def test_handles_exception_without_message(self) -> None:
        exc = RuntimeError()
        with pytest.raises(RuntimeError):
            _handle_error(_noop_container, exc, {})

    def test_marks_json_serialization_typeerror_as_permanent(self) -> None:
        exc = TypeError('Object of type DocumentTable is not JSON serializable')
        assert is_permanent_failure(exc) is True

    def test_does_not_mark_unrelated_typeerror_as_permanent(self) -> None:
        assert is_permanent_failure(TypeError('bad operand type')) is False


class TestShouldMarkFailed:
    """Tests for _should_mark_failed retry logic."""

    def test_permanent_failure_always_marks_failed(self) -> None:
        """Permanent failures mark failed regardless of retry count."""
        exc = TypeError('Object of type DocumentTable is not JSON serializable')
        assert _should_mark_failed(exc, retry_count=0, max_attempts=3) is True
        assert _should_mark_failed(exc, retry_count=1, max_attempts=3) is True
        assert _should_mark_failed(exc, retry_count=2, max_attempts=3) is True

    def test_non_permanent_failure_first_retry_does_not_mark(self) -> None:
        """Non-permanent failure on first retry (retry_count=0) does not mark failed."""
        exc = RuntimeError('transient network error')
        assert _should_mark_failed(exc, retry_count=0, max_attempts=3) is False

    def test_non_permanent_failure_middle_retry_does_not_mark(self) -> None:
        """Non-permanent failure on middle retry (retry_count=1) does not mark failed."""
        exc = RuntimeError('transient network error')
        assert _should_mark_failed(exc, retry_count=1, max_attempts=3) is False

    def test_non_permanent_failure_last_retry_marks_failed(self) -> None:
        """Non-permanent failure on last retry (retry_count=2) marks failed."""
        exc = RuntimeError('transient network error')
        assert _should_mark_failed(exc, retry_count=2, max_attempts=3) is True

    def test_non_permanent_failure_no_retry_count_does_not_mark(self) -> None:
        """Non-permanent failure without retry_count does not mark failed (backward compat)."""
        exc = RuntimeError('transient network error')
        assert _should_mark_failed(exc, retry_count=None, max_attempts=3) is False


class TestMarkVersionFailedRetry:
    """Tests for mark_version_failed with retry logic."""

    @pytest.mark.asyncio
    async def test_non_permanent_first_retry_does_not_update_db(self) -> None:
        """Non-permanent failure on first retry should not call repository."""
        container = MagicMock()
        container.document_repository = MagicMock()
        container.document_repository.update_document_version_state = AsyncMock()

        exc = RuntimeError('transient network error')
        event = {'company_id': 'c1', 'version_id': 'v1'}

        await mark_version_failed(container, event, exc, retry_count=0, max_attempts=3)

        container.document_repository.update_document_version_state.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_non_permanent_last_retry_updates_db(self) -> None:
        """Non-permanent failure on last retry should call repository to mark failed."""
        repo = MagicMock()
        repo.update_document_version_state = AsyncMock(return_value=True)
        container = MagicMock()
        container.document_repository = repo

        exc = RuntimeError('transient network error')
        event = {'company_id': 'c1', 'version_id': 'v1'}

        await mark_version_failed(container, event, exc, retry_count=2, max_attempts=3)

        repo.update_document_version_state.assert_awaited_once_with('c1', 'v1', state='failed')

    @pytest.mark.asyncio
    async def test_permanent_failure_always_updates_db(self) -> None:
        """Permanent failure should call repository to mark failed on any retry."""
        repo = MagicMock()
        repo.update_document_version_state = AsyncMock(return_value=True)
        container = MagicMock()
        container.document_repository = repo

        exc = TypeError('Object of type DocumentTable is not JSON serializable')
        event = {'company_id': 'c1', 'version_id': 'v1'}

        await mark_version_failed(container, event, exc, retry_count=0, max_attempts=3)

        repo.update_document_version_state.assert_awaited_once_with('c1', 'v1', state='failed')


class TestHandler:
    """Tests for the main Lambda handler function."""

    @pytest.fixture
    def mock_container(self) -> MagicMock:
        """Create a mock container with worker set."""
        container = MagicMock()
        worker_set = MagicMock()
        container.step_functions_worker_set = worker_set
        return container

    @pytest.fixture
    def mock_worker(self) -> AsyncMock:
        """Create a mock step worker."""
        worker = AsyncMock()
        worker.handle = AsyncMock(return_value={'status': 'completed', 'data': 'test'})
        return worker

    @patch('finsight.entrypoints.ingestion.worker._get_container')
    def test_handler_successful_execution(
        self, mock_get_container: MagicMock, mock_container: MagicMock, mock_worker: AsyncMock
    ) -> None:
        """Test successful handler execution with valid step."""
        mock_get_container.return_value = mock_container
        mock_container.step_functions_worker_set.get.return_value = mock_worker

        event = {
            'step': 'ReadRoute',
            'state': {
                'company_id': 'test-company',
                'document_id': 'test-doc',
                'version_id': 'test-version',
            },
        }

        result = handler(event, None)

        assert result == {'status': 'completed', 'data': 'test'}
        # The worker should receive the merged event (state merged into event)
        expected_worker_event = {
            'step': 'ReadRoute',
            'state': {
                'company_id': 'test-company',
                'document_id': 'test-doc',
                'version_id': 'test-version',
            },
            'company_id': 'test-company',
            'document_id': 'test-doc',
            'version_id': 'test-version',
        }
        mock_worker.handle.assert_awaited_once_with(expected_worker_event)
        mock_container.step_functions_worker_set.get.assert_called_once_with('read')

    @patch('finsight.entrypoints.ingestion.worker._get_container')
    def test_handler_uses_public_worker_interface(
        self, mock_get_container: MagicMock, mock_container: MagicMock
    ) -> None:
        """Real workers expose handle(); no private method is part of the contract."""

        class PublicWorker:
            def __init__(self) -> None:
                self.events: list[dict[str, Any]] = []

            async def handle(self, event: dict[str, Any]) -> dict[str, Any]:
                self.events.append(event)
                return {'status': 'completed', 'source': 'handle'}

        worker = PublicWorker()
        mock_get_container.return_value = mock_container
        mock_container.step_functions_worker_set.get.return_value = worker

        event = {'step': 'Scan', 'state': {'company_id': 'test-company'}}
        result = handler(event, None)

        assert result == {'status': 'completed', 'source': 'handle'}
        assert worker.events == [event]

    @patch('finsight.entrypoints.ingestion.worker._get_container')
    def test_handler_all_known_steps(
        self, mock_get_container: MagicMock, mock_container: MagicMock, mock_worker: AsyncMock
    ) -> None:
        """Test handler works for all known step types."""
        mock_get_container.return_value = mock_container
        mock_container.step_functions_worker_set.get.return_value = mock_worker

        steps = [
            'Scan',
            'ReadRoute',
            'Chunk',
            'Delta',
            'Embed',
            'SaveCommit',
            'CascadeCacheClear',
            'Completion',
        ]
        expected_keys = ['scan', 'read', 'chunk', 'delta', 'embed', 'save', 'cascade', 'cache']

        for step, expected_key in zip(steps, expected_keys, strict=False):
            mock_worker.handle.reset_mock()
            mock_container.step_functions_worker_set.get.reset_mock()

            event = {'step': step, 'state': {'company_id': 'test-company'}}
            result = handler(event, None)

            assert result == {'status': 'completed', 'data': 'test'}
            mock_container.step_functions_worker_set.get.assert_called_with(expected_key)

    @patch('finsight.entrypoints.ingestion.worker._get_container')
    def test_handler_worker_not_found(
        self, mock_get_container: MagicMock, mock_container: MagicMock
    ) -> None:
        """Test handler propagates error so Step Functions Catch/DLQ triggers."""
        mock_get_container.return_value = mock_container
        mock_container.step_functions_worker_set.get.return_value = None

        event = {'step': 'ReadRoute', 'state': {'company_id': 'test-company'}}
        with pytest.raises(RuntimeError, match='Step worker "read" not found'):
            handler(event, None)

    @patch('finsight.entrypoints.ingestion.worker._get_container')
    def test_handler_worker_raises_exception(
        self, mock_get_container: MagicMock, mock_container: MagicMock, mock_worker: AsyncMock
    ) -> None:
        """Test handler propagates worker exception to Step Functions."""
        mock_get_container.return_value = mock_container
        mock_container.step_functions_worker_set.get.return_value = mock_worker
        mock_worker.handle.side_effect = ValueError('worker failed')

        event = {'step': 'ReadRoute', 'state': {'company_id': 'test-company'}}
        with pytest.raises(ValueError, match='worker failed'):
            handler(event, None)

    @patch('finsight.entrypoints.ingestion.worker._get_container')
    def test_handler_container_missing_worker_set(self, mock_get_container: MagicMock) -> None:
        """Test handler propagates error when container has no worker set."""
        container = MagicMock()
        container.step_functions_worker_set = None
        container.workers = None
        mock_get_container.return_value = container

        event = {'step': 'ReadRoute', 'state': {'company_id': 'test-company'}}
        with pytest.raises(RuntimeError, match='Worker set not available in container'):
            handler(event, None)

    @patch('finsight.entrypoints.ingestion.worker._get_container')
    def test_handler_step_missing_from_event(self, mock_get_container: MagicMock) -> None:
        """Test handler propagates error when step field is missing."""
        event = {'state': {'company_id': 'test-company', 'document_id': 'test-doc'}}
        with pytest.raises(ValueError, match='Step name not found in event'):
            handler(event, None)

    @patch('finsight.entrypoints.ingestion.worker._get_container')
    def test_handler_returns_non_dict_result_wrapped(
        self, mock_get_container: MagicMock, mock_container: MagicMock, mock_worker: AsyncMock
    ) -> None:
        """Test handler wraps non-dict results in a dict."""
        mock_get_container.return_value = mock_container
        mock_container.step_functions_worker_set.get.return_value = mock_worker
        mock_worker.handle = AsyncMock(return_value='raw string result')

        event = {'step': 'ReadRoute', 'state': {'company_id': 'test-company'}}
        result = handler(event, None)

        assert result == {'result': 'raw string result'}

    def test_handler_catches_base_exception(self) -> None:
        """Test that handler catches Exception (not BaseException)."""
        source = inspect.getsource(handler)
        assert 'except Exception' in source
        assert 'except BaseException' not in source
