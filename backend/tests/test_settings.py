import pytest

from app.settings import (
    DEV_PASSWORD,
    Settings,
    SettingsError,
    load_settings,
)

PROD_URL = "postgresql+psycopg://nutrilog_app:s3cret@db:5432/nutrilog"


def test_defaults_are_development_and_safe() -> None:
    settings = load_settings({})
    assert settings.app_env == "development"
    assert settings.docs_enabled is True
    assert settings.min_app_version == "0.0.0"
    assert settings.apk_url is None


def test_production_loads_with_safe_values() -> None:
    settings = load_settings(
        {
            "APP_ENV": "production",
            "DATABASE_URL": PROD_URL,
            "MIN_APP_VERSION": "1.2.3",
            "APK_URL": "https://example.invalid/nutrilog.apk",
        }
    )
    assert settings.docs_enabled is False
    assert settings.min_app_version == "1.2.3"
    assert settings.apk_url == "https://example.invalid/nutrilog.apk"


def test_unknown_app_env_is_rejected() -> None:
    with pytest.raises(SettingsError, match="APP_ENV"):
        load_settings({"APP_ENV": "prod"})


def test_production_requires_database_url() -> None:
    with pytest.raises(SettingsError, match="DATABASE_URL"):
        load_settings({"APP_ENV": "production"})


def test_production_refuses_dev_password() -> None:
    url = f"postgresql+psycopg://nutrilog:{DEV_PASSWORD}@db:5432/nutrilog"
    with pytest.raises(SettingsError, match="development password"):
        load_settings({"APP_ENV": "production", "DATABASE_URL": url})


def test_production_refuses_missing_password() -> None:
    url = "postgresql+psycopg://nutrilog@db:5432/nutrilog"
    with pytest.raises(SettingsError, match="password"):
        load_settings({"APP_ENV": "production", "DATABASE_URL": url})


def test_production_refuses_unparsable_database_url() -> None:
    with pytest.raises(SettingsError, match="DATABASE_URL"):
        load_settings({"APP_ENV": "production", "DATABASE_URL": "not a url"})


def test_error_message_never_contains_the_password() -> None:
    url = f"postgresql+psycopg://nutrilog:{DEV_PASSWORD}@db:5432/nutrilog"
    with pytest.raises(SettingsError) as info:
        load_settings({"APP_ENV": "production", "DATABASE_URL": url})
    assert url not in str(info.value)


def test_development_allows_dev_password() -> None:
    url = f"postgresql+psycopg://nutrilog:{DEV_PASSWORD}@localhost/nutrilog"
    assert load_settings({"DATABASE_URL": url}).database_url == url


def test_production_requires_https_apk_url() -> None:
    with pytest.raises(SettingsError, match="APK_URL"):
        load_settings(
            {
                "APP_ENV": "production",
                "DATABASE_URL": PROD_URL,
                "APK_URL": "http://example.invalid/nutrilog.apk",
            }
        )


@pytest.mark.parametrize(
    "value", ["1", "1.2", "1.2.3.4", "v1.2.3", "1.2.x", "", "1.02.3"]
)
def test_min_app_version_must_be_plain_semver(value: str) -> None:
    with pytest.raises(SettingsError, match="MIN_APP_VERSION"):
        load_settings({"MIN_APP_VERSION": value})


def test_settings_is_immutable() -> None:
    settings = Settings(app_env="development", database_url=None)
    with pytest.raises(AttributeError):
        settings.app_env = "production"  # type: ignore[misc]
