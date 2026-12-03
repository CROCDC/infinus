"""Infinus: walking guides for any place, read or heard, found by GPS."""

from app.factory import create_app

app = create_app()

__all__ = ["app", "create_app"]
