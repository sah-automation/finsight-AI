"""Base adapters shared across all adapter implementations."""

from .base_repository import BaseRepository, set_rls_context

__all__ = ['BaseRepository', 'set_rls_context']
