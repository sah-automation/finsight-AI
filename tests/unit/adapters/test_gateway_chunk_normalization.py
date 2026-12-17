"""Regression: gateway must serialize litellm chunk objects as dicts, not repr strings."""

from __future__ import annotations

from typing import Any

import pytest

from finsight.adapters.gateway import _to_jsonable_chunk


@pytest.mark.unit
class TestChunkNormalization:
    def test_dict_passthrough(self) -> None:
        chunk = {'choices': [{'delta': {'content': 'hi'}}]}
        assert _to_jsonable_chunk(chunk) == chunk

    def test_model_dump_object(self) -> None:
        class Chunk:
            def model_dump(self) -> dict[str, Any]:
                return {'choices': [{'delta': {'content': 'hi'}}], 'model': 'm'}

        assert _to_jsonable_chunk(Chunk()) == {
            'choices': [{'delta': {'content': 'hi'}}],
            'model': 'm',
        }

    def test_dict_method_object(self) -> None:
        class Chunk:
            def dict(self) -> dict[str, Any]:
                return {'choices': [{'delta': {'content': 'hi'}}]}

        assert _to_jsonable_chunk(Chunk()) == {'choices': [{'delta': {'content': 'hi'}}]}

    def test_string_chunk_not_repr_blob(self) -> None:
        # should not happen, but must not crash
        out = _to_jsonable_chunk('hello')
        assert isinstance(out, dict)
        assert out['choices'][0]['delta']['content'] == 'hello'
