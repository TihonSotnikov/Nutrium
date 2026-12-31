"""Configuration and bounded, thread-safe selection of recognition routes."""

from dataclasses import dataclass
from math import isfinite
from random import choices
from threading import Lock
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

MODEL = "openai/gpt-6-luna"
PHOTO_MODEL = "google/gemini-3.8-flash"
POLZA_URL = "https://polza.ai/api/v1/chat/completions"


class Tariff(BaseModel):
    """Optional operator-supplied snapshot; never treated as actual billing."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    input_rub_per_million: float = Field(ge=0, allow_inf_nan=False)
    output_rub_per_million: float = Field(ge=0, allow_inf_nan=False)
    cached_rub_per_million: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class ChatRoute(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    name: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    url: str
    key: SecretStr
    model: str = Field(default=MODEL, pattern=r"^[a-zA-Z0-9._~/-]{1,160}$")
    weight: float = Field(default=1, ge=0, le=10000, allow_inf_nan=False)
    history_verified: bool = False
    cost_unit: Literal["rub", "pnp"] | None = None
    tariff: Tariff | None = None
    zdr: bool = False

    @field_validator("url")
    @classmethod
    def validate_url(cls, value):
        url = urlsplit(value)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
            or not url.path.endswith("/chat/completions")
            or any(c.isspace() for c in value)
        ):
            raise ValueError("Use a complete HTTPS chat/completions endpoint.")
        return value

    @property
    def enabled(self):
        return bool(self.weight and self.key.get_secret_value())

    @property
    def identity(self):
        return self.name, self.url, self.model

    def for_photos(self):
        # Additional routes are explicitly configured by the operator.
        if self.name not in ("polza", "nodul", "routerai"):
            return self
        prefix = "global-1/" if self.name == "nodul" else ""
        # The configured text tariff must not be used to price a photo.
        return self.model_copy(update={"model": prefix + PHOTO_MODEL, "tariff": None})


def route_order(routes, *, text_only=False):
    """Draw without replacement, then prefer Nodul over RouterAI for text."""
    remaining = list(routes)
    result = []
    while remaining:
        route = choices(remaining, weights=[r.weight for r in remaining], k=1)[0]
        result.append(route)
        remaining.remove(route)
    if text_only:
        # Swap only this pair so Polza and any additional routes keep their slots.
        names = [route.name for route in result]
        if "routerai" in names and "nodul" in names:
            first, second = names.index("routerai"), names.index("nodul")
            if first < second:
                result[first], result[second] = result[second], result[first]
    return result


@dataclass
class Health:
    failures: int = 0
    blocked_until: float = 0
    cooldown: int = 60
    probing: bool = False
    epoch: int = 0


@dataclass(frozen=True)
class Ticket:
    identity: tuple[str, str, str]
    epoch: int
    probe: bool


class RouteCircuit:
    """Two consecutive route failures open a circuit; one trial after cooldown.

    State is process-local, shared by worker threads, and deliberately contains
    no credentials or request contents. An obsolete in-flight response cannot
    close a circuit opened by newer failures.
    """

    def __init__(self, clock=monotonic):
        self.clock = clock
        self.lock = Lock()
        self.health = {}

    def acquire(self, route):
        with self.lock:
            state = self.health.setdefault(route.identity, Health())
            if state.probing or state.blocked_until > self.clock():
                return None
            probe = bool(state.blocked_until)
            if probe:
                state.probing = True
            return Ticket(route.identity, state.epoch, probe)

    def finish(self, ticket, healthy):
        """True=healthy, False=route failure, None=no health evidence."""
        with self.lock:
            state = self.health[ticket.identity]
            if ticket.epoch != state.epoch:
                return
            if ticket.probe:
                state.probing = False
            if healthy is True:
                state.failures = 0
                state.blocked_until = 0
                state.cooldown = 60
                if ticket.probe:
                    state.epoch += 1
            elif healthy is False:
                state.failures += 1
                if ticket.probe or state.failures >= 2:
                    if ticket.probe:
                        state.cooldown = min(state.cooldown * 2, 900)
                    state.blocked_until = self.clock() + state.cooldown
                    state.epoch += 1
            elif ticket.probe:
                # A cancelled/denied trial is not evidence of recovery.
                state.blocked_until = self.clock() + state.cooldown


def nonnegative_number(value):
    try:
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
            and value >= 0
        )
    except OverflowError:
        return False


def capture_usage(metrics, route, usage):
    """Capture billing even when a paid response cannot be parsed."""
    if not isinstance(usage, dict):
        return
    for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = usage.get(field)
        if nonnegative_number(value) and int(value) == value:
            metrics[field] = int(value)
    for field, parent, child in (
        ("cached_tokens", "prompt_tokens_details", "cached_tokens"),
        ("reasoning_tokens", "completion_tokens_details", "reasoning_tokens"),
    ):
        details = usage.get(parent)
        value = details.get(child) if isinstance(details, dict) else None
        if nonnegative_number(value) and int(value) == value:
            metrics[field] = int(value)
    cost = usage.get("cost_rub")
    unit = "rub"
    if not nonnegative_number(cost):
        cost = usage.get("cost")
        unit = route.cost_unit
    if unit and nonnegative_number(cost):
        rub = cost * (100 if unit == "pnp" else 1)
        if nonnegative_number(rub):
            metrics.update(cost_amount=cost, cost_unit=unit, cost_rub=rub, cost_source="reported")
    if route.tariff:
        metrics["tariff"] = route.tariff.model_dump()
        if "prompt_tokens" in metrics and "completion_tokens" in metrics:
            prompt, output = metrics["prompt_tokens"], metrics["completion_tokens"]
            cached = min(prompt, metrics.get("cached_tokens", 0))
            tariff = route.tariff
            cached_rate = tariff.cached_rub_per_million
            estimate = (
                (prompt - cached) * tariff.input_rub_per_million
                + cached
                * (cached_rate if cached_rate is not None else tariff.input_rub_per_million)
                + output * tariff.output_rub_per_million
            ) / 1_000_000
            if isfinite(estimate):
                metrics["estimated_cost_rub"] = estimate
