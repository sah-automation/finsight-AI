"""Ingestion pipeline orchestrator."""

from __future__ import annotations

from typing import Any

from .pipeline_step_worker import PipelineStepWorker


def _read_result_has_text(read_result: Any) -> bool:
    """Whether the read step extracted any text.

    The handoff payload carries ``text_length`` instead of the document text
    (issue #513); the legacy content fields stay supported for direct callers.
    """
    if not isinstance(read_result, dict):
        return False
    length = read_result.get('text_length')
    if isinstance(length, (int, float)) and not isinstance(length, bool):
        return length > 0
    rr = read_result.get('reader_result')
    text = str(getattr(rr, 'text', '') or '')
    if not text:
        text = str(read_result.get('text') or read_result.get('extracted_text') or '')
    return bool(text.strip())


class IngestionPipeline(PipelineStepWorker):
    step_name = 'pipeline'

    async def run_pipeline(self, *args: Any, **kwargs: Any) -> Any:
        results = []
        # Thread inter-step context explicitly: each step receives the context
        # produced by the previous step via kwargs["context"]. Never rely on a
        # module-level dictionary.
        context = (
            kwargs.get('context')
            or kwargs.get('ctx')
            or kwargs.get('step_context')
            or kwargs.get('run_context')
        )
        for index, step_name in enumerate(('read', 'delta', 'chunk', 'embed', 'save', 'cascade')):
            self.step_name = step_name
            if context is not None:
                kwargs['context'] = context
            else:
                kwargs.pop('context', None)
            r = await self._handle_request(*args, **kwargs)
            results.append(r)
            self.step_name = 'pipeline'
            if isinstance(r, dict):
                new_context = r.get('context')
                if new_context is not None:
                    context = new_context
            if index == 0:
                read_result = r if isinstance(r, dict) else None
                if not _read_result_has_text(read_result):
                    # Do not run downstream commit on a zero-content extraction.
                    break
        self.step_name = 'pipeline'

        # A run is successful only when extraction produced text and chunking produced
        # chunks; status is judged from the read and chunk step results. Neither
        # payload carries document content (issue #513), only length/counters.
        status = 'completed'
        read_result = results[0] if results else None
        chunk_result = results[2] if len(results) > 2 else None
        chunk_count = 0
        try:
            if isinstance(chunk_result, dict):
                value = chunk_result.get('chunk_count')
                if isinstance(value, (list, tuple)):
                    chunk_count = len(value)
                elif value is not None:
                    chunk_count = int(value)
        except Exception:
            chunk_count = 0
        if len(results) < 6 or chunk_count <= 0 or not _read_result_has_text(read_result):
            status = 'failed'
            if isinstance(read_result, dict):
                cid = read_result.get('company_id')
                vid = read_result.get('version_id')
                if cid is not None and vid is not None:
                    await self._update_state(None, cid, vid, 'failed')
        return {'pipeline': results, 'status': status, 'chunks': chunk_count}

    async def run_all(self, *args: Any, **kwargs: Any) -> Any:
        return await self.run_pipeline(*args, **kwargs)
