"""Immutable, versioned contracts shared by agents."""

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlsplit
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.enums import AgentId, DecisionAction, Timeframe

PositiveDecimal = Annotated[Decimal, Field(gt=Decimal("0"))]
Probability = Annotated[Decimal, Field(ge=Decimal("0"), le=Decimal("1"))]


class ContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid", frozen=True, validate_assignment=True, str_strip_whitespace=True
    )


class AgentEnvelope(ContractModel):
    schema_version: str = "1.0"
    message_id: str = Field(min_length=1, max_length=128)
    correlation_id: str = Field(min_length=1, max_length=128)
    agent_id: AgentId
    created_at_utc: datetime
    instrument: str | None = Field(default=None, min_length=1, max_length=32)
    timeframe: Timeframe | None = None
    data_as_of_utc: datetime | None = None
    model_version: str | None = None
    strategy_version: str | None = None
    confidence: Probability | None = None
    warnings: tuple[str, ...] = ()
    provenance: tuple[str, ...] = ()

    @field_validator("created_at_utc", "data_as_of_utc")
    @classmethod
    def utc_only(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("timestamps must be UTC-aware")
        return value


class NewsArticleContent(ContractModel):
    """Versioned Agent 3 → Agent 4 article payload stored with each immutable revision."""

    schema_version: Literal["1.0"] = "1.0"
    article_key: str | None = Field(default=None, min_length=1, max_length=256)
    revision_no: int | None = Field(default=None, ge=1)
    title: str = Field(min_length=1)
    summary: str
    provider: str = Field(default="unknown", min_length=1, max_length=128)
    source_kind: str = Field(default="news", min_length=1, max_length=64)


class NewsSourceProvenance(ContractModel):
    """Immutable source terms/trust metadata captured with one article revision."""

    source_key: str = Field(min_length=1, max_length=128)
    provider: str = Field(min_length=1, max_length=128)
    terms_reference: str = Field(min_length=1, max_length=2048)
    source_kind: str = Field(min_length=1, max_length=64)
    access_mode: str = Field(min_length=1, max_length=64)
    trust_basis: str = Field(min_length=1, max_length=64)
    reliability_calibration: str = Field(default="uncalibrated", min_length=1, max_length=64)

    @field_validator("terms_reference")
    @classmethod
    def terms_reference_must_be_https(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() != "https"
            or parsed.hostname is None
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("terms_reference must be an absolute HTTPS URL without credentials")
        return value


class NewsArticleContentV2(ContractModel):
    """Agent 3 → Agent 4 article and source-provenance snapshot."""

    schema_version: Literal["2.0"] = "2.0"
    article_key: str = Field(min_length=1, max_length=256)
    revision_no: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=1024)
    summary: str = Field(max_length=20000)
    url: str | None = Field(default=None, max_length=4096)
    language: str | None = Field(default=None, max_length=32)
    published_at_utc: datetime
    source_context: NewsSourceProvenance

    @field_validator("published_at_utc")
    @classmethod
    def published_time_must_be_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("published_at_utc must be UTC-aware")
        return value

    @field_validator("url")
    @classmethod
    def article_url_must_be_absolute_https(cls, value: str | None) -> str | None:
        if value is None:
            return value
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() != "https"
            or parsed.hostname is None
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
        ):
            raise ValueError(
                "article URL must be canonical absolute HTTPS "
                "without credentials or fragment"
            )
        return value

    @property
    def content_sha256(self) -> str:
        """Hash article text, public metadata and the immutable source context."""
        payload = self.model_dump(mode="json", exclude={"article_key", "revision_no"})
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


class MarketQuote(ContractModel):
    instrument: str = Field(min_length=1, max_length=32)
    bid: PositiveDecimal
    ask: PositiveDecimal
    observed_at_utc: datetime
    source: str = Field(min_length=1, max_length=128)
    source_time_epoch_ms: int | None = None
    broker_timezone: str | None = None
    broker_time: datetime | None = None

    @field_validator("observed_at_utc")
    @classmethod
    def utc_only(cls, value: datetime) -> datetime:
        if value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("observed_at_utc must be UTC-aware")
        return value

    @field_validator("broker_time")
    @classmethod
    def broker_time_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() is None:
            raise ValueError("broker_time must be timezone-aware")
        return value

    @model_validator(mode="after")
    def valid_spread(self) -> "MarketQuote":
        if self.ask < self.bid:
            raise ValueError("ask cannot be lower than bid")
        return self


class TradeDecision(AgentEnvelope):
    agent_id: AgentId = AgentId.AGENT_06_DECISION
    action: DecisionAction
    thesis: str = Field(min_length=1, max_length=4000)
    entry_price: PositiveDecimal | None = None
    stop_loss: PositiveDecimal | None = None
    take_profit: PositiveDecimal | None = None
    expires_at_utc: datetime | None = None
    invalidation_conditions: tuple[str, ...] = ()

    @field_validator("expires_at_utc")
    @classmethod
    def expiry_utc_only(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.utcoffset() != UTC.utcoffset(value):
            raise ValueError("expires_at_utc must be UTC-aware")
        return value

    @model_validator(mode="after")
    def validate_levels(self) -> "TradeDecision":
        levels = (self.entry_price, self.stop_loss, self.take_profit)
        if self.action in (DecisionAction.BUY, DecisionAction.SELL):
            if any(v is None for v in levels) or self.expires_at_utc is None:
                raise ValueError("BUY/SELL requires entry, stop, target and expiry")
            assert (
                self.entry_price is not None
                and self.stop_loss is not None
                and self.take_profit is not None
            )
            if (
                self.action is DecisionAction.BUY
                and not self.stop_loss < self.entry_price < self.take_profit
            ):
                raise ValueError("BUY requires stop_loss < entry_price < take_profit")
            if (
                self.action is DecisionAction.SELL
                and not self.take_profit < self.entry_price < self.stop_loss
            ):
                raise ValueError("SELL requires take_profit < entry_price < stop_loss")
        elif any(v is not None for v in levels) or self.expires_at_utc is not None:
            raise ValueError("HOLD/NO_TRADE cannot contain executable price levels")
        return self


class RiskDecision(AgentEnvelope):
    """Risk result record only; it does not mint an approval token."""

    agent_id: AgentId = AgentId.AGENT_08_RISK_PORTFOLIO
    approved: bool
    proposal_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    reason_codes: tuple[str, ...] = ()
    expires_at_utc: datetime | None = None

    @model_validator(mode="after")
    def approved_result_has_expiry(self) -> "RiskDecision":
        if self.approved and self.expires_at_utc is None:
            raise ValueError("approved risk decision requires an expiry")
        return self
