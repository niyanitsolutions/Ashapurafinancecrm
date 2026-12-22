import re
from datetime import date
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


def google_url(value):
    if not value:
        return ""
    p = urlsplit(value)
    valid = (
        p.hostname == "g.page"
        and bool(re.fullmatch(r"/r/[A-Za-z0-9_-]+/review/?", p.path))
        and not p.query
    ) or (
        p.hostname == "search.google.com"
        and p.path == "/local/writereview"
        and set(parse_qs(p.query)) == {"placeid"}
        and len(parse_qs(p.query)["placeid"]) == 1
    )
    if p.scheme != "https" or p.username or p.password or p.port or p.fragment or not valid:
        raise ValueError(
            "Use the Google Business Profile g.page/r/.../review link or search.google.com/local/writereview?placeid=... link."
        )
    return value


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ReviewSettings(Strict):
    business_name: str = Field(default="Ashapura Financial Services", min_length=1, max_length=120)
    use_company_logo: bool = True
    brand_colour: str = Field(default="#ff7900", pattern=r"^#[0-9a-fA-F]{6}$")
    welcome_heading: str = Field(default="Share your experience", min_length=1, max_length=150)
    welcome_description: str = Field(
        default="We welcome honest feedback about your experience.", max_length=1000
    )
    thank_you: str = Field(
        default="Thank you for sharing your feedback.", min_length=1, max_length=500
    )
    business_profile_name: str = Field(default="Ashapura Financial Services", max_length=120)
    google_review_url: str = Field(
        default="https://search.google.com/local/writereview?placeid=ChIJkZAbnW9trjsR0TuzT-aQzJw",
        max_length=500,
    )
    enabled: bool = True
    show_name: bool = True
    show_phone: bool = False
    questions: list[str] = Field(default_factory=list, max_length=10)
    privacy_notice: str = Field(
        default="Your feedback is saved privately in our CRM for service improvement. Posting on Google is optional and separate.",
        min_length=1,
        max_length=2000,
    )
    consent_required: bool = True

    _google = field_validator("google_review_url")(google_url)

    @field_validator("questions")
    @classmethod
    def questions_valid(cls, values):
        if any(not v.strip() or len(v) > 300 for v in values):
            raise ValueError("Each question must contain 1–300 characters.")
        return values


class Active(Strict):
    active: bool


class FeedbackCreate(Strict):
    visit_token: UUID
    request_key: UUID
    rating: int = Field(ge=1, le=5)
    name: str = Field(default="", max_length=120)
    phone: str = Field(default="", pattern=r"^(?:[6-9][0-9]{9})?$")
    comment: Annotated[str, StringConstraints(strip_whitespace=False)] = Field(
        default="", max_length=4000
    )
    answers: list[str] = Field(default_factory=list, max_length=10)
    consent: bool = False
    website: str = Field(default="", max_length=200)  # honeypot; never displayed to humans

    @field_validator("answers")
    @classmethod
    def answers_valid(cls, values):
        if any(len(v) > 1000 for v in values):
            raise ValueError("Answers may contain at most 1000 characters.")
        return values


class FeedbackEdit(Strict):
    note: str = Field(default="", max_length=2000)
    follow_up_required: bool = False
    assignee_id: str | None = None
    follow_up_status: Literal["not_started", "in_progress", "resolved"] = "not_started"


class ReviewFilters(Strict):
    search: str = Field(default="", max_length=120)
    rating: int | None = Field(default=None, ge=1, le=5)
    campaign_id: str | None = Field(default=None, max_length=36)
    date_from: date | None = None
    date_to: date | None = None
    page: int = Field(default=1, ge=1, le=100000)
    page_size: int = Field(default=20, ge=1, le=100)


class Suggestion(Strict):
    prompt: str = Field(min_length=3, max_length=500)
    language: str = Field(default="en", max_length=30)
    category: str = Field(default="general", max_length=60)
    active: bool = True


class SuggestionImport(Strict):
    rows: list[Suggestion] = Field(max_length=500)


class Campaign(Strict):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    active: bool = True
