from unittest.mock import patch

import boto3
import pytest

from shared import settings


def test_missing_env_var_names_it(monkeypatch):
    monkeypatch.delenv("PANPAN_BUCKET_NAME")
    with pytest.raises(settings.SettingsError, match="PANPAN_BUCKET_NAME"):
        settings.bucket_name()


def test_secret_reads_secure_string(aws_mock):
    assert settings.gmail_password() == "test-password"
    assert settings.appscript_token() == "secret-token"


def test_secret_is_cached_per_container(aws_mock):
    real_client = boto3.client
    with patch("boto3.client", side_effect=real_client) as client:
        settings.gmail_password()
        settings.gmail_password()
    assert client.call_count == 1


def test_missing_param_env_var_names_it(monkeypatch, aws_mock):
    monkeypatch.delenv("PANPAN_GMAIL_PASSWORD_PARAM")
    with pytest.raises(settings.SettingsError, match="PANPAN_GMAIL_PASSWORD_PARAM"):
        settings.gmail_password()


def test_experiment_products_key():
    assert settings.experiment_products_key("exp1", "a") == "experiments/products_list_exp1_a.json"
