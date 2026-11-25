"""B-internal notice contract; not an A/DB or public HTTP schema."""
from datetime import date as Date, datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError


class NoticeModel(BaseModel):
    model_config = ConfigDict(extra="forbid", revalidate_instances="always", frozen=True)


class NoticeInput(NoticeModel):
    notice_id: str = Field(min_length=1, max_length=255)
    title: str | None = Field(default=None, max_length=500)
    content: str = Field(min_length=1, max_length=30000)
    source_url: str | None = Field(default=None, max_length=2000)
    published_at: Date | datetime | None = None
    version: str | None = Field(default=None, max_length=255)

    @field_validator("notice_id", "content")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("blank required notice field")
        return value

    @field_validator("published_at", mode="before")
    @classmethod
    def reject_numeric_timestamp(cls, value):
        if value is not None and not isinstance(value, (str, Date, datetime)):
            raise ValueError("published_at must be ISO text or date")
        return value

    @field_validator("title", "version")
    @classmethod
    def optional_nonblank(cls, value):
        return value if value and value.strip() else None

    @field_validator("source_url")
    @classmethod
    def valid_source(cls, value):
        if value is None or not value.strip():
            return None
        parts = urlsplit(value)
        if (parts.scheme not in {"http", "https"} or not parts.hostname
                or parts.username is not None or parts.password is not None
                or any(c.isspace() or ord(c) < 32 for c in value)):
            raise ValueError("invalid source URL")
        return value


class Evidence(NoticeModel):
    field: Literal["title", "content"]
    quote: str = Field(min_length=1, max_length=600)

    @field_validator("quote")
    @classmethod
    def nonblank_quote(cls, value):
        if not value.strip():
            raise ValueError("blank evidence")
        return value


class GroundedFact(NoticeModel):
    text: str = Field(min_length=1, max_length=300)
    evidence: tuple[Evidence, ...] = Field(min_length=1, max_length=3)

    @field_validator("text")
    @classmethod
    def nonblank_text(cls, value):
        if not value.strip():
            raise ValueError("blank fact")
        return value


class Deadline(NoticeModel):
    kind: Literal["specified", "open_ended", "not_applicable", "unknown"] = Field(
        description="specified: one explicit final deadline with year/month/day, even without a clock; unknown: absent, missing year, relative or ambiguous deadline; not_applicable: only informational notices without an applicable deadline")
    date: Date | None = Field(default=None, description="Required non-null YYYY-MM-DD when kind is specified, including date-only; otherwise null")
    local_time: str | None = Field(default=None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$",
                                   description="HH:MM only for an explicit adjacent 24-hour clock; null for date-only and non-specified deadlines")
    raw_text: str | None = Field(default=None, min_length=1, max_length=600,
                                 description="Required non-null verbatim deadline phrase when specified, including date-only; keep incomplete/relative deadline text when unknown and present")
    evidence: tuple[Evidence, ...] = Field(default_factory=tuple, max_length=3,
                                         description="At least one exact source quote for specified, open_ended and not_applicable; include a quote for an explicit incomplete deadline")

    @field_validator("date", mode="before")
    @classmethod
    def date_only(cls, value):
        if value is not None and not (type(value) is Date or (isinstance(value, str) and len(value) == 10 and value[4] == "-" and value[7] == "-")):
            raise ValueError("deadline must be an ISO calendar date")
        return value

    @model_validator(mode="after")
    def check_kind(self):
        if self.kind == "specified":
            if self.date is None or not self.raw_text or not self.evidence:
                raise PydanticCustomError(
                    "specified_deadline_fields_required",
                    "specified deadline requires date, raw text and evidence",
                    {"missing_date": self.date is None, "missing_raw_text": not self.raw_text,
                     "missing_evidence": not self.evidence},
                )
        elif self.date is not None or self.local_time is not None:
            raise PydanticCustomError("non_specified_deadline_values", "only specified deadline may have a date or time")
        if self.kind in {"open_ended", "not_applicable"} and not self.evidence:
            raise PydanticCustomError("known_deadline_evidence_required", "known deadline kind requires evidence")
        return self


class NoticeInterpretation(NoticeModel):
    notice_id: str = Field(min_length=1, max_length=255)
    kind: Literal["application", "informational", "unknown"]
    kind_evidence: tuple[Evidence, ...] = Field(default_factory=tuple, max_length=3)
    topics: tuple[GroundedFact, ...] = Field(default_factory=tuple, max_length=8)
    eligibility_kind: Literal["stated", "unknown", "not_applicable"] = Field(
        description="stated: explicit eligibility facts; unknown: absent or unclear criteria (including recruitment); not_applicable: only informational notices without applicable eligibility")
    requirements: tuple[GroundedFact, ...] = Field(default_factory=tuple, max_length=8)
    actions: tuple[GroundedFact, ...] = Field(default_factory=tuple, max_length=6)
    deadline: Deadline

    @model_validator(mode="after")
    def check_states(self):
        if self.kind != "unknown" and not self.kind_evidence:
            raise PydanticCustomError("known_kind_evidence_required", "known notice kind requires evidence")
        if self.eligibility_kind == "stated" and not self.requirements:
            raise PydanticCustomError("stated_eligibility_requires_requirements", "stated eligibility requires requirements")
        if self.eligibility_kind != "stated" and self.requirements:
            raise PydanticCustomError("nonstated_eligibility_has_requirements", "only stated eligibility may have requirements")
        if self.kind != "informational" and (self.eligibility_kind == "not_applicable"
                or self.deadline.kind == "not_applicable"):
            raise PydanticCustomError(
                "not_applicable_requires_informational",
                "not applicable requires informational notice",
                {"invalid_eligibility": self.eligibility_kind == "not_applicable",
                 "invalid_deadline": self.deadline.kind == "not_applicable"},
            )
        return self


class NoticeAnalysis(NoticeModel):
    notice_id: str
    notice_version: str
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_url: str | None
    published_at: Date | datetime | None
    interpretation: NoticeInterpretation
