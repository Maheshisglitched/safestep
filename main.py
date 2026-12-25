"""Root-level FastAPI entrypoint for Vercel and standard ASGI hosts."""

from backend.main import app

__all__ = ["app"]
