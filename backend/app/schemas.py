"""Pydantic request/response schemas for Trinetra API."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class CheckScriptRequest(BaseModel):
    site_id: str = Field(default="tiruvannamalai", pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    language: str = Field(default="en", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")
    title: str = Field(default="Untitled script", max_length=200)
    script: str = Field(..., min_length=1)

    @field_validator("site_id", mode="before")
    @classmethod
    def normalize_site_id(cls, v: object) -> object:
        if isinstance(v, str):
            return v.strip().lower()
        return v

    @field_validator("language", mode="before")
    @classmethod
    def normalize_language(cls, v: object) -> object:
        if isinstance(v, str):
            parts = v.strip().split("-")
            if len(parts) == 2:
                return f"{parts[0].lower()}-{parts[1].upper()}"
            return v.strip().lower()
        return v

    @field_validator("script")
    @classmethod
    def non_blank_script(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("script must not be blank.")
        return v


class UpdateClaimRequest(BaseModel):
    rewrite_text: Optional[str] = Field(default=None, max_length=4000)
    verdict_action: Optional[Literal["approve", "reject"]] = None


class ReviewRecordRequest(BaseModel):
    action: Literal["approve", "reject", "supersede"]
    reviewer: Optional[str] = Field(default=None, max_length=200)
    note: Optional[str] = Field(default=None, max_length=1000)
    superseded_by: Optional[str] = Field(default=None, max_length=100)


class ReviewSourceRequest(BaseModel):
    status: Literal["candidate", "approved"]
    base_url: Optional[str] = Field(default=None, max_length=500)
    licence: Optional[str] = Field(default=None, max_length=300)
    access_notes: Optional[str] = Field(default=None, max_length=1000)


class VisitorQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    site_id: str = Field(default="tiruvannamalai", pattern=r"^[a-z0-9][a-z0-9_-]{1,63}$")
    language: str = Field(default="en", pattern=r"^[a-z]{2}(-[A-Z]{2})?$")

    @field_validator("site_id", mode="before")
    @classmethod
    def normalize_site_id(cls, v: object) -> object:
        return v.strip().lower() if isinstance(v, str) else v

    @field_validator("language", mode="before")
    @classmethod
    def normalize_language(cls, v: object) -> object:
        if isinstance(v, str):
            parts = v.strip().split("-")
            return f"{parts[0].lower()}-{parts[1].upper()}" if len(parts) == 2 else v.strip().lower()
        return v

    @field_validator("query")
    @classmethod
    def non_blank_query(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("query must not be blank.")
        return v


class PublicCheckRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    language: str = Field(default="en", max_length=8)

    @field_validator("query")
    @classmethod
    def non_blank_public_query(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("query must not be blank.")
        return v

    @field_validator("language")
    @classmethod
    def normalize_public_language(cls, v: str) -> str:
        low = (v or "en").strip().lower()
        return low if low in {"en", "ta", "hi", "te", "kn"} else "en"


class PublicTTSRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=2500)
    language: str = Field(default="en", max_length=8)

    @field_validator("text")
    @classmethod
    def non_blank_tts_text(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("text must not be blank.")
        return v

    @field_validator("language")
    @classmethod
    def normalize_tts_language(cls, v: str) -> str:
        low = (v or "en").strip().lower()
        return low if low in {"en", "ta", "hi", "te", "kn"} else "en"


class NearMeRequest(BaseModel):
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
