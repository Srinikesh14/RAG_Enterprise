"""SQLAlchemy declarative base."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


from enterprise_rag_api.db import models as _models  # noqa: E402,F401
