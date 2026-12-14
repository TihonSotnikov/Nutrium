"""Runtime settings and the separate public launch configuration checklist."""

import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from nutrium.providers import MODEL, POLZA_URL, ChatRoute, Tariff

TEMPORARY_LINK = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def telegram_id(value: str) -> int:
    value = value.strip()
    if not value.isascii() or not value.isdecimal() or len(value) > 16:
        raise ValueError("Invalid Telegram ID.")
    result = int(value)
    if not 0 < result < 2**52:
        raise ValueError("Invalid Telegram ID.")
    return result


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", env_ignore_empty=True, hide_input_in_errors=True
    )
    miniapp_url: str = ""
    database_url: str = "postgresql+psycopg://nutrium:nutrium@localhost:5432/nutrium"
    telegram_token: SecretStr = SecretStr("")
    test_telegram_token: SecretStr = SecretStr("")
    polza_key: SecretStr = SecretStr("")
    polza_recognition_weight: float = Field(default=1, ge=0, le=10000, allow_inf_nan=False)
    polza_tariff: Tariff | None = None
    nodul_key: SecretStr = SecretStr("")
    nodul_history_verified: bool = False
    nodul_recognition_weight: float = Field(default=1, ge=0, le=10000, allow_inf_nan=False)
    nodul_tariff: Tariff | None = None
    routerai_key: SecretStr = SecretStr("")
    routerai_history_verified: bool = False
    routerai_recognition_weight: float = Field(default=1, ge=0, le=10000, allow_inf_nan=False)
    routerai_tariff: Tariff | None = None
    additional_recognition_routes: list[ChatRoute] = Field(default_factory=list)
    voice_model: str = "openai/whisper-large-v3-turbo"
    allowlist: str = ""
    admin_ids: str = ""
    pilot: bool = True
    beta_tools: bool = True
    pilot_paid_until: datetime | None = None
    synthetic: bool = True
    data_processing_review: str = ""
    legal_document_version: str = Field(default="", pattern=r"^[A-Za-z0-9._-]{0,32}$")
    terms_url: str = TEMPORARY_LINK
    user_agreement_url: str = TEMPORARY_LINK
    privacy_policy_url: str = TEMPORARY_LINK
    data_processing_url: str = TEMPORARY_LINK
    data_consent_url: str = TEMPORARY_LINK
    support_url: str = TEMPORARY_LINK
    catalog_contact: str = ""
    polza_history_verified: bool = False
    deletion_secret: SecretStr = SecretStr("")
    deletion_journal: str = ""
    independent_recovery_location: str = ""
    food_quota: int = Field(default=12, ge=0)
    food_quota_hours: float = Field(default=6, gt=0)
    catalog_enabled: bool = False
    provider_calls_per_account: int = Field(default=120, ge=0)
    provider_calls_global: int = Field(default=1200, ge=0)

    @field_validator("pilot_paid_until")
    @classmethod
    def expiry_in_utc(cls, value):
        if value is not None:
            if value.utcoffset() is None:
                raise ValueError("PILOT_PAID_UNTIL requires a timezone.")
            return value.astimezone(UTC)

    @field_validator(
        "terms_url",
        "user_agreement_url",
        "privacy_policy_url",
        "data_processing_url",
        "data_consent_url",
        "support_url",
    )
    @classmethod
    def https_url(cls, value):
        url = urlsplit(value)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or any(character.isspace() for character in value)
        ):
            raise ValueError("Use an HTTPS URL.")
        return value

    @field_validator("admin_ids", "allowlist")
    @classmethod
    def valid_telegram_ids(cls, value):
        for item in value.split(","):
            if item.strip():
                telegram_id(item)
        return value

    @property
    def legacy_tester_ids(self) -> set[int]:
        return {telegram_id(value) for value in self.allowlist.split(",") if value.strip()}

    @property
    def administrator_ids(self) -> set[int]:
        return {telegram_id(value) for value in self.admin_ids.split(",") if value.strip()}

    @property
    def legal_links(self) -> dict[str, str]:
        return {
            "Условия использования": self.terms_url,
            "Пользовательское соглашение": self.user_agreement_url,
            "Политика конфиденциальности": self.privacy_policy_url,
            "Обработка данных": self.data_processing_url,
            "Согласие на обработку данных": self.data_consent_url,
        }

    @property
    def published_legal_version(self) -> str:
        if (
            not self.synthetic
            and self.data_processing_review
            and TEMPORARY_LINK not in self.legal_links.values()
        ):
            return self.legal_document_version
        return ""

    def commercial_launch_gaps(self) -> tuple[str, ...]:
        return tuple(
            name
            for name, ready in (
                ("published legal documents and processing review", self.published_legal_version),
                ("public support URL", self.support_url != TEMPORARY_LINK),
                ("catalogue contact", not self.catalog_enabled or self.catalog_contact),
                ("independent recovery storage", self.independent_recovery_location),
            )
            if not ready
        )

    @property
    def configured_recognition_routes(self) -> list[ChatRoute]:
        routes = [
            ChatRoute(
                name="polza",
                url=POLZA_URL,
                key=self.polza_key,
                model=MODEL,
                weight=self.polza_recognition_weight,
                history_verified=self.polza_history_verified,
                cost_unit="rub",
                tariff=self.polza_tariff,
            ),
            ChatRoute(
                name="nodul",
                url="https://router.nodul.ru/api/v1/chat/completions",
                key=self.nodul_key,
                model="global-1/" + MODEL,
                weight=self.nodul_recognition_weight,
                history_verified=self.nodul_history_verified,
                cost_unit="pnp",
                tariff=self.nodul_tariff,
                zdr=True,
            ),
            ChatRoute(
                name="routerai",
                url="https://routerai.ru/api/v1/chat/completions",
                key=self.routerai_key,
                model=MODEL,
                weight=self.routerai_recognition_weight,
                history_verified=self.routerai_history_verified,
                cost_unit="rub",
                tariff=self.routerai_tariff,
            ),
            *self.additional_recognition_routes,
        ]
        if len({r.name for r in routes}) != len(routes):
            raise RuntimeError("Recognition route names must be unique.")
        return routes

    @property
    def recognition_routes(self) -> list[ChatRoute]:
        return [
            r
            for r in self.configured_recognition_routes
            if r.enabled and (r.name == "polza" or r.history_verified)
        ]

    @property
    def recognition_available(self) -> bool:
        return bool(self.recognition_routes)

    @property
    def voice_available(self) -> bool:
        return bool(self.voice_model and self.polza_key.get_secret_value())

    @property
    def bot_token(self):
        return self.test_telegram_token if self.synthetic else self.telegram_token

    def check_deployment(self):
        url = urlsplit(self.miniapp_url)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
            or any(character.isspace() for character in self.miniapp_url)
        ):
            raise RuntimeError(
                "MINIAPP_URL must be an HTTPS application URL without credentials or query."
            )
        if not self.synthetic and not self.pilot:
            raise RuntimeError("Real traffic requires the closed-beta allowlist.")
        if (
            self.pilot
            and not self.administrator_ids
            and (not self.synthetic or not self.legacy_tester_ids)
        ):
            raise RuntimeError("Set a nonempty ADMIN_IDS for the closed pilot.")
        if not self.bot_token.get_secret_value():
            raise RuntimeError(
                "Set TEST_TELEGRAM_TOKEN for synthetic testing or TELEGRAM_TOKEN for real traffic."
            )
        if self.synthetic and self.test_telegram_token == self.telegram_token:
            raise RuntimeError("Use a different Telegram bot for synthetic testing.")
        if self.synthetic and (
            self.polza_key.get_secret_value()
            or any(r.enabled for r in self.configured_recognition_routes)
            or self.catalog_enabled
        ):
            raise RuntimeError("Use real mode for live model and catalogue integrations.")
        if not self.synthetic:
            if len(self.deletion_secret.get_secret_value()) < 32:
                raise RuntimeError("Set a stable high-entropy deletion secret.")
            self.check_journal()
            for route in self.configured_recognition_routes:
                if route.enabled and not route.history_verified:
                    raise RuntimeError(
                        f"Verify request-history and data-processing rules for {route.name}."
                    )
            if self.polza_key.get_secret_value() and not self.polza_history_verified:
                raise RuntimeError("Verify that Polza request-history storage is disabled.")

    def check_journal(self):
        if self.synthetic:
            return
        journal = Path(self.deletion_journal)
        if (
            not self.deletion_journal
            or not journal.is_file()
            or journal.is_symlink()
            or not os.access(journal, os.R_OK | os.W_OK)
            or not os.access(journal.parent, os.W_OK | os.X_OK)
        ):
            raise RuntimeError("Initialize the writable persistent deletion journal.")
