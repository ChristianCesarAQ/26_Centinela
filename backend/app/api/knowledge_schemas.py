"""Contratos HTTP de la administración de la base de conocimiento."""

from pydantic import BaseModel, ConfigDict, Field

from app.rag.store import MAX_TEXT_CHARS


class DocumentSummary(BaseModel):
    id: str
    title: str
    kind: str
    date: str | None
    characters: int
    fragments: int


class DocumentDetail(DocumentSummary):
    text: str


class DocumentList(BaseModel):
    items: list[DocumentSummary]
    total: int


class DocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)


class DocumentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    text: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
