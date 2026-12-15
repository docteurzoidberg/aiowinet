"""The profile list (``python -m aiowinet profiles``)."""

import json
import sys

import pytest

from aiowinet import __main__ as cli
from aiowinet.dialects import DIALECTS, PROFILES
from aiowinet.listing import catalog, format_catalog, main


def test_catalog_lists_every_profile_of_every_dialect():
    data = catalog()
    assert [d["name"] for d in data["dialects"]] == list(DIALECTS)
    listed = [p["name"] for d in data["dialects"] for p in d["profiles"]]
    assert sorted(listed) == sorted(PROFILES)


def test_catalog_entry_of_the_invicta_profile():
    params = next(d for d in catalog()["dialects"] if d["name"] == "params")
    model1 = params["profiles"][0]
    assert model1 == {
        "name": "params_model1",
        "verified": True,
        "verified_on": "Invicta Fontica 8, module firmware 0.42",
        "writable": True,
        "stoves": ["Invicta: Fontica 8"],
    }
    # Profiles are listed in selection order: the fallback comes last.
    assert params["profiles"][-1]["name"] == "params_generic"
    assert params["profiles"][-1]["writable"] is False


def test_text_output():
    text = format_catalog(catalog())
    assert 'Dialect "params"' in text
    assert "params_model1  " in text
    assert "stoves: Invicta: Fontica 8" in text
    assert "experimental, read only" in text
    assert "any board no other profile recognises" in text


def test_command_line_json(capsys):
    assert main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out) == catalog()


@pytest.mark.parametrize(
    ("argv", "code"),
    [(["profiles"], 0), ([], 2), (["unknown"], 2)],
)
def test_entry_point_dispatch(monkeypatch, capsys, argv, code):
    monkeypatch.setattr(sys, "argv", ["aiowinet", *argv])
    assert cli.run() == code
    out, err = capsys.readouterr()
    if code:
        assert "python -m aiowinet profiles" in err
    else:
        assert "params_model1" in out
