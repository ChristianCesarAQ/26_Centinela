from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base declarativa cuyos metadatos usa Alembic para gestionar el esquema."""
