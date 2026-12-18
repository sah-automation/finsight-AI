"""Prompt construction for structured-answer generation (issue #561).

The model only writes explanatory text; tables and charts are rendered by the
UI from the pre-computed blocks and are never re-derived by the model.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

    from finsight.domain.entities.answer import AnswerBlock

STRUCTURED_SYSTEM_PROMPT = (
    'Answer only from provided data. Cite sources. '
    'Do not include citation markers like [1], URLs, document IDs, or a sources list; '
    'the UI renders sources separately. '
    'Never compute numbers; repeat computed results exactly as given.\n\n'
    'You are given pre-computed structured data blocks (tables, charts). '
    'Your task is to write explanatory text that references these blocks. '
    'The blocks will be rendered separately by the UI.'
)


def _first(obj: Any, *names: str) -> Any:
    for name in names:
        value = getattr(obj, name, None)
        if value is None and isinstance(obj, dict):
            value = obj.get(name)
        if value is not None:
            return value
    return None


def block_summaries(blocks: list[AnswerBlock]) -> list[str]:
    """Describe non-text blocks for the generation prompt."""
    summaries: list[str] = []
    for block in blocks:
        block_type = getattr(block, 'block_type', 'unknown')
        if block_type == 'table':
            title = getattr(block, 'title', 'Table')
            headers = getattr(block, 'headers', [])
            rows = getattr(block, 'rows', [])
            summaries.append(f'TABLE: {title}\nHeaders: {headers}\nRows: {len(rows)} rows of data')
        elif block_type == 'chart':
            chart_id = getattr(block, 'chart_id', 'chart')
            spec = getattr(block, 'spec', {})
            summaries.append(
                f'CHART: {chart_id} ({spec.get("chart_type", "unknown")})\n'
                f'KPIs: {spec.get("kpi_codes", [])}'
            )
    return summaries


def context_messages(
    candidates: list[Any], chunk_text: Callable[[Any], str]
) -> list[dict[str, str]]:
    """Include up to ten cited context excerpts for citation grounding."""
    lines: list[str] = []
    for index, item in enumerate(candidates[:10], start=1):
        text = chunk_text(item).strip()
        if not text:
            continue
        page = _first(item, 'page_number', 'page')
        label = f'[{index}]'
        if page is not None and str(page).strip():
            label = f'{label} (page {page})'
        lines.append(f'{label}\n{text}')
    if not lines:
        return []
    return [
        {
            'role': 'user',
            'content': 'Context excerpts for citations:\n\n' + '\n\n'.join(lines),
        }
    ]
