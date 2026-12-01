"""Runtime settings read from the environment.

Unsafe production settings stop the application at start-up instead of
running with a weak configuration.
"""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

DEV_PASSWORD = "localdev"  # the development-only password from compose.yaml
_SEMVER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


class SettingsError(RuntimeError):
    """The configuration is invalid or unsafe. The message is safe to log."""


@dataclass(frozen=True)
class Settings:
    app_env: Literal["development", "production"]
    database_url: str | None
    min_app_version: str = "0.0.0"
    apk_url: str | None = None

    @property
    def docs_enabled(self) -> bool:
        return self.app_env != "production"


def _check_database_url(url: str | None) -> None:
    if not url:
        raise SettingsError("DATABASE_URL is required when APP_ENV=production")
    try:
        parsed = make_url(url)
    except ArgumentError:
        raise SettingsError("DATABASE_URL is not a valid database URL") from None
    if not parsed.password:
        raise SettingsError("DATABASE_URL must contain a password in production")
    if parsed.password == DEV_PASSWORD:
        raise SettingsError(
            "DATABASE_URL uses the development password; refusing to start in production"
        )


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if environ is None else environ
    raw_env = env.get("APP_ENV", "development")
    app_env: Literal["development", "production"]
    if raw_env == "development":
        app_env = "development"
    elif raw_env == "production":
        app_env = "production"
    else:
        raise SettingsError("APP_ENV must be 'development' or 'production'")

    min_app_version = env.get("MIN_APP_VERSION", "0.0.0")
    if not _SEMVER.fullmatch(min_app_version):
        raise SettingsError("MIN_APP_VERSION must look like 1.2.3")

    apk_url = env.get("APK_URL") or None
    database_url = env.get("DATABASE_URL") or None

    if app_env == "production":
        _check_database_url(database_url)
        if apk_url is not None and not apk_url.startswith("https://"):
            raise SettingsError("APK_URL must start with https:// in production")

    return Settings(
        app_env=app_env,
        database_url=database_url,
        min_app_version=min_app_version,
        apk_url=apk_url,
    )
