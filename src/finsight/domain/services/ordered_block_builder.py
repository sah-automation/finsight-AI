"""Pure domain service building ordered document blocks from a ReaderResult."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from finsight.domain.entities.document_ordered_block import DocumentOrderedBlock

from ._ordered_block_builder_offsets import (
    assign_viewer_offsets,
    heading_level_from_style,
    locate_chunk_ranges,
    locate_flat_ranges,
)

if TYPE_CHECKING:
    from finsight.core.types import CompanyId
    from finsight.domain.value_objects.reader_result import ReaderResult
    from finsight.domain.value_objects.word_heading_rule import WordHeadingRule

_DEFAULT_HEADING_LEVEL = 3


class OrderedBlockBuilder:
    """Turn reader-native ordered items into positioned, chunk-linked blocks."""

    def build(
        self,
        reader_result: ReaderResult,
        chunks: list[Any],
        *,
        company_id: CompanyId,
        version_id: str,
        document_id: str = '',
        heading_rule: WordHeadingRule | None = None,
        persisted_tables: list[Any] | None = None,
    ) -> list[DocumentOrderedBlock]:
        raw_items = self._stream_items(reader_result, persisted_tables)
        flat_ranges = locate_flat_ranges(reader_result.text, raw_items)
        chunk_ranges = locate_chunk_ranges(reader_result.text, chunks)
        positioned = assign_viewer_offsets(raw_items)
        return self._to_blocks(
            positioned,
            flat_ranges,
            chunks,
            chunk_ranges,
            company_id=company_id,
            version_id=version_id,
            document_id=document_id,
            heading_rule=heading_rule,
        )

    @classmethod
    def _stream_items(
        cls,
        reader_result: ReaderResult,
        persisted_tables: list[Any] | None = None,
    ) -> list[dict[str, Any]]:
        stream = list(getattr(reader_result, 'ordered_stream', None) or [])
        if stream:
            items = [dict(item) for item in stream]
        else:
            # Readers without style metadata (PDF, Excel, CSV, scanned) emit no
            # heading levels; their text lines become paragraphs in read order.
            lines = [line for line in reader_result.text.split('\n') if line.strip()]
            cursor = 0
            items = []
            for line in lines:
                found = reader_result.text.find(line, cursor)
                if found < 0:
                    continue
                items.append({'kind': 'paragraph', 'text': line, 'flat_text': line})
                cursor = found + len(line)
            for table_id, row_end in _table_refs(persisted_tables):
                items.append(
                    {
                        'kind': 'table',
                        'table_id': table_id,
                        'row_start': 0,
                        'row_end': row_end,
                    }
                )
        return _apply_persisted_table_ids(items, persisted_tables)

    @staticmethod
    def _resolve_heading_level(
        item: dict[str, Any], heading_rule: WordHeadingRule | None
    ) -> int | None:
        level = heading_level_from_style(item)
        if level is not None:
            return level
        if heading_rule is not None and item.get('kind') == 'heading':
            return heading_rule.level_for(
                str(item.get('text') or ''),
                is_bold=bool(item.get('is_bold', False)),
            )
        return None

    @staticmethod
    def _link_ranges(
        item: dict[str, Any],
        flat_range: tuple[int, int] | None,
        chunks: list[Any],
        chunk_ranges: list[tuple[int, int]],
    ) -> dict[str, Any]:
        linked = dict(item)
        if flat_range is None:
            return linked
        flat_start, flat_end = flat_range
        for chunk, (chunk_start, chunk_end) in zip(chunks, chunk_ranges, strict=True):
            start = max(flat_start, chunk_start)
            end = min(flat_end, chunk_end)
            if end <= start:
                continue
            linked['chunk_id'] = str(chunk.chunk_id)
            if item.get('kind') != 'table':
                linked['chunk_body_start'] = start - chunk_start
                linked['chunk_body_end'] = end - chunk_start
            break
        return linked

    def _to_blocks(
        self,
        positioned: list[dict[str, Any]],
        flat_ranges: list[tuple[int, int] | None],
        chunks: list[Any],
        chunk_ranges: list[tuple[int, int]],
        *,
        company_id: CompanyId,
        version_id: str,
        document_id: str,
        heading_rule: WordHeadingRule | None,
    ) -> list[DocumentOrderedBlock]:
        linked_items = [
            self._link_ranges(item, flat_range, chunks, chunk_ranges)
            for item, flat_range in zip(positioned, flat_ranges, strict=True)
        ]
        bounds = _compute_chunk_bounds(linked_items)
        return [
            self._build_block(
                order,
                item,
                bounds,
                company_id=company_id,
                version_id=version_id,
                document_id=document_id,
                heading_rule=heading_rule,
            )
            for order, item in enumerate(linked_items)
        ]

    def _build_block(
        self,
        order: int,
        item: dict[str, Any],
        bounds: dict[str, tuple[int, int]],
        *,
        company_id: CompanyId,
        version_id: str,
        document_id: str,
        heading_rule: WordHeadingRule | None,
    ) -> DocumentOrderedBlock:
        kind = str(item.get('kind') or 'paragraph')
        heading_level = self._resolve_heading_level(item, heading_rule)
        if kind == 'heading' and heading_level is None:
            heading_level = _DEFAULT_HEADING_LEVEL
        chunk_id = item.get('chunk_id')
        first_last = bounds.get(str(chunk_id)) if chunk_id is not None else None
        return DocumentOrderedBlock(
            company_id=company_id,
            version_id=version_id,
            document_id=document_id,
            block_order=order,
            block_type=kind,  # type: ignore[arg-type]
            text=str(item.get('text') or '') if kind != 'table' else None,
            heading_level=heading_level if kind == 'heading' else None,
            start_char=int(item['start_char']),
            end_char=int(item['end_char']),
            table_id=str(item['table_id']) if kind == 'table' and item.get('table_id') else None,
            table_row_start=_optional_int(item, kind, 'table_row_start', 'row_start'),
            table_row_end=_optional_int(item, kind, 'table_row_end', 'row_end'),
            page_number=(int(item['page_number']) if item.get('page_number') is not None else None),
            chunk_id=str(chunk_id) if chunk_id is not None else None,
            chunk_body_start=item.get('chunk_body_start'),
            chunk_body_end=item.get('chunk_body_end'),
            first_block_order=first_last[0] if first_last else None,
            last_block_order=first_last[1] if first_last else None,
            section_heading=(
                str(item['section_heading']) if item.get('section_heading') is not None else None
            ),
        )


def _compute_chunk_bounds(items: list[dict[str, Any]]) -> dict[str, tuple[int, int]]:
    bounds: dict[str, tuple[int, int]] = {}
    for order, item in enumerate(items):
        chunk_id = item.get('chunk_id')
        if chunk_id is not None:
            low, high = bounds.get(str(chunk_id), (order, order))
            bounds[str(chunk_id)] = (min(low, order), max(high, order))
    return bounds


def _optional_int(item: dict[str, Any], kind: str, primary: str, alias: str) -> int | None:
    if kind != 'table':
        return None
    value = item.get(primary, item.get(alias))
    return int(value) if value is not None else None


def _table_refs(persisted_tables: list[Any] | None) -> list[tuple[str, int]]:
    refs: list[tuple[str, int]] = []
    for table in persisted_tables or []:
        payload = getattr(table, 'payload', None)
        if not isinstance(payload, dict):
            payload = table if isinstance(table, dict) else {}
        table_id = payload.get('table_id') or getattr(table, 'table_id', None)
        rows = payload.get('rows') or []
        refs.append(
            (str(table_id) if table_id else f'table-{len(refs) + 1}', max(0, len(rows) - 1))
        )
    return refs


def _apply_persisted_table_ids(
    items: list[dict[str, Any]], persisted_tables: list[Any] | None
) -> list[dict[str, Any]]:
    if not persisted_tables:
        return items
    refs = _table_refs(persisted_tables)
    table_index = 0
    for item in items:
        if item.get('kind') != 'table':
            continue
        if table_index >= len(refs):
            raise ValueError('ordered stream contains more tables than persisted document_tables')
        item['table_id'], item['row_end'] = refs[table_index]
        table_index += 1
    return items


__all__ = ['OrderedBlockBuilder']
