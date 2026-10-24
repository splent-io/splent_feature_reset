"""[tool.splent.config_schema] says what config.py says.

The schema is what product:validate checks a product's value against and
what the framework resolves at boot, so every key of [tool.splent.config]
is in it and its defaults are the ones inject_config falls back to.
"""

import tomllib
from pathlib import Path

import pytest
from flask import Flask

from splent_io.splent_feature_reset.config import inject_config

schema = pytest.importorskip("splent_framework.params.schema")

PYPROJECT = Path(__file__).resolve().parents[5] / "pyproject.toml"


@pytest.fixture
def data():
    if not PYPROJECT.is_file():
        pytest.skip("an installed package ships no pyproject.toml")
    with open(PYPROJECT, "rb") as handle:
        return tomllib.load(handle)


@pytest.fixture
def declared(data):
    return schema.read_pyproject("splent_feature_reset", data)


def test_the_schema_can_be_used(declared):
    assert declared.errors == []


def test_every_setting_is_declared(declared, data):
    assert set(declared.params) == set(data["tool"]["splent"]["config"])


def test_the_defaults_are_the_ones_inject_config_keeps(declared, monkeypatch):
    for key in declared.params:
        monkeypatch.delenv(key, raising=False)
    app = Flask(__name__)
    inject_config(app)
    for key, param in declared.params.items():
        assert param.default == app.config[key], key


@pytest.mark.parametrize("value", [0, -60, "an hour"])
def test_a_value_that_is_not_a_positive_number_is_refused(declared, value):
    with pytest.raises(schema.ParamError, match="whole number of at least 1"):
        declared.params["RESET_TOKEN_MAX_AGE"].convert(value)
