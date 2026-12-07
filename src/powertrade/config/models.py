"""Typed, validated configuration models.

All assumptions of the platform are declared in ``config/default.yaml`` and
validated here, so a typo or an impossible value fails loudly at start-up
instead of silently changing a result.
"""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SourceName = Literal["smard", "energy_charts", "netztransparenz"]
Quantity = Literal["price", "energy", "power"]
Nature = Literal["actual", "forecast"]
Resolution = Literal["quarterhour", "hour"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class MarketConfig(_Strict):
    """Market conventions for the DE-LU bidding zone."""

    timezone: str = "Europe/Berlin"
    bidding_zone: str = "DE-LU"
    zone_start: dt.date
    quarter_hour_mtu_start: dt.date
    price_floor_eur_mwh: float
    price_cap_eur_mwh: float

    @model_validator(mode="after")
    def _check_bounds(self) -> MarketConfig:
        if self.price_floor_eur_mwh >= self.price_cap_eur_mwh:
            raise ValueError("price_floor_eur_mwh must be below price_cap_eur_mwh")
        return self


class StorageConfig(_Strict):
    raw_dir: str = "data/raw"
    processed_dir: str = "data/processed"
    reports_dir: str = "reports"


class HttpConfig(_Strict):
    timeout_s: float = Field(gt=0)
    max_retries: int = Field(ge=0, le=10)
    backoff_base_s: float = Field(ge=0)
    min_interval_s: float = Field(ge=0)
    user_agent: str


class CacheConfig(_Strict):
    final_after_days: int = Field(ge=1)
    max_age_hours: float = Field(gt=0)


class SmardSourceConfig(_Strict):
    base_url: str


class EnergyChartsSourceConfig(_Strict):
    base_url: str


class NetztransparenzSourceConfig(_Strict):
    base_url: str
    token_url: str
    min_interval_s: float = Field(ge=0)


class SourcesConfig(_Strict):
    smard: SmardSourceConfig
    energy_charts: EnergyChartsSourceConfig
    netztransparenz: NetztransparenzSourceConfig


class AvailabilityRule(_Strict):
    """Value for local delivery day D is public at ``time`` on D + offset_days."""

    kind: Literal["delivery_day_offset"]
    offset_days: int
    time: dt.time


class FallbackSpec(_Strict):
    source: Literal["energy_charts"]
    endpoint: Literal["price", "public_power"]
    key: str


class SeriesConfig(_Strict):
    """One market time series and how to obtain and interpret it."""

    description: str
    source: SourceName
    quantity: Quantity
    nature: Nature
    availability: str
    smard_id: int | None = None
    region: str | None = None
    endpoint: str | None = None
    key: str | None = None
    start: dt.date | None = None
    end: dt.date | None = None
    min_value: float | None = None
    max_value: float | None = None
    optional: bool = False
    fallback: FallbackSpec | None = None

    @model_validator(mode="after")
    def _check_source_fields(self) -> SeriesConfig:
        if self.source == "smard" and (self.smard_id is None or self.region is None):
            raise ValueError("SMARD series need smard_id and region")
        if self.source == "energy_charts" and (self.endpoint is None or self.key is None):
            raise ValueError("Energy-Charts series need endpoint and key")
        if self.source == "netztransparenz" and self.endpoint is None:
            raise ValueError("Netztransparenz series need endpoint")
        if self.start and self.end and self.start >= self.end:
            raise ValueError("series start must be before end")
        return self


class PlatformConfig(_Strict):
    """Root configuration object."""

    market: MarketConfig
    storage: StorageConfig
    http: HttpConfig
    cache: CacheConfig
    sources: SourcesConfig
    availability_rules: dict[str, AvailabilityRule]
    series: dict[str, SeriesConfig]

    @field_validator("series")
    @classmethod
    def _non_empty(cls, value: dict[str, SeriesConfig]) -> dict[str, SeriesConfig]:
        if not value:
            raise ValueError("at least one series must be configured")
        return value

    @model_validator(mode="after")
    def _check_rules_exist(self) -> PlatformConfig:
        missing = {
            f"{key}: {s.availability}"
            for key, s in self.series.items()
            if s.availability not in self.availability_rules
        }
        if missing:
            raise ValueError(f"unknown availability rule(s): {sorted(missing)}")
        return self
