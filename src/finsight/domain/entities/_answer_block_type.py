"""Shared literal type for structured answer block discriminators."""

from __future__ import annotations

from typing import Literal

BlockType = Literal['text', 'table', 'chart']
