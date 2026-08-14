"""ORM models. Importing this package registers every model on Base.metadata."""

from app.db.models.user import UserAccount

__all__ = ["UserAccount"]
