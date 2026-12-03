"""Request / response models (they also drive the Swagger docs at /docs)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class RepositoryCreate(BaseModel):
    name: str = Field(..., examples=["E-Commerce Management System"])
    source: str = Field(
        ..., description="Local directory path on the server, or a Git URL to clone",
        examples=["https://github.com/your-org/your-repo.git"],
    )
    description: str = ""
    branch: Optional[str] = Field(None, description="Git branch (Git sources only)")
    id: Optional[str] = Field(None, description="Custom repository id (slug); generated if omitted")
    include_tests: bool = True
    embedding_backend: Optional[str] = Field(None, description="auto | sbert | tfidf")


class ReindexRequest(BaseModel):
    pull: bool = Field(True, description="Re-clone Git sources before indexing")
    embedding_backend: Optional[str] = None


class RepositoryOut(BaseModel):
    id: str
    name: str
    description: str = ""
    source: str
    languages: list[str]
    file_count: int
    chunk_count: int
    total_lines: int
    embedder: str
    indexed_at: str


class SearchRequest(BaseModel):
    query: str = Field(..., examples=["approve high value order"])
    top_k: int = Field(10, ge=1, le=50)


class RerunRequest(BaseModel):
    top_k: Optional[int] = Field(None, ge=1, le=50)
    min_relevance: Optional[int] = Field(None, ge=0, le=100)


class HealthOut(BaseModel):
    status: str
    version: str
    embedding_backend: str
    sbert_available: bool
    repositories: int
