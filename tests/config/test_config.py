import pydantic
import pytest

from powertrade.config import config_fingerprint, load_config


def test_default_config_loads_and_is_stable() -> None:
    cfg = load_config()
    assert cfg.market.timezone == "Europe/Berlin"
    assert cfg.series["price_da"].smard_id == 4169
    assert config_fingerprint(cfg) == config_fingerprint(load_config())


def test_unknown_availability_rule_is_rejected() -> None:
    raw = load_config().model_dump(mode="json")
    raw["series"]["load"]["availability"] = "whenever"
    with pytest.raises(pydantic.ValidationError, match="unknown availability rule"):
        type(load_config()).model_validate(raw)


def test_smard_series_needs_id() -> None:
    raw = load_config().model_dump(mode="json")
    raw["series"]["load"]["smard_id"] = None
    with pytest.raises(pydantic.ValidationError, match="smard_id"):
        type(load_config()).model_validate(raw)


def test_unknown_keys_are_rejected() -> None:
    raw = load_config().model_dump(mode="json")
    raw["market"]["price_cap"] = 1
    with pytest.raises(pydantic.ValidationError):
        type(load_config()).model_validate(raw)
