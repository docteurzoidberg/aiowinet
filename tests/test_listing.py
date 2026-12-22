"""The profile list (``python -m aiowinet profiles``)."""

import json
import sys

import pytest

from aiowinet import __main__ as cli
from aiowinet.dialects import DIALECTS, PROFILES
from aiowinet.listing import FUNCTIONS, catalog, format_catalog, main
from aiowinet.testing import FAKE_MODULES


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
        "integration": model1["integration"],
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
    assert 'fake module FakeRavelliStove("ktr_air"), published answers' in text
    assert "writes: set point, power level, on/off (toggle), alarm clearing" in text
    assert "fallback for boards no other profile recognises; no fake module" in text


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


# The integration state of every profile, frozen: recognition, read only, fake
# module (class, argument, frames), then one letter per function of FUNCTIONS
# (r read, w write, - absent) and the forms of on/off, alarms and alarm
# clearing. A change here changes what the census sheet of the project says.
_FROZEN = {
    "ram_eep_generic": (
        "fallback",
        True,
        None,
        "rrrr-r--rrr",
        (None, "last_alarm", None),
    ),
    "ram_eep_micronova": (
        "by_name",
        False,
        ("FakeRamEepStove", [], "synthetic"),
        "rrwwwr--wrr",
        ("toggle", "last_alarm", None),
    ),
    "ram_eep_bestove": (
        "signature",
        True,
        ("FakeBestoveStove", [], "published"),
        "rrrr-r--r--",
        (None, "bits", None),
    ),
    "params_model1": (
        "signature",
        False,
        ("FakeParamsStove", [], "published"),
        "rrwwwrw-ww-",
        ("toggle", "bits", "request"),
    ),
    "params_model0": (
        "signature",
        False,
        ("FakeParams079Stove", [], "published"),
        "rrwwwr-----",
        ("toggle", "bits", None),
    ),
    "params_model5_air": (
        "signature",
        False,
        ("FakeParams017Stove", [], "published"),
        "rrwwwr-----",
        ("toggle", "bits", None),
    ),
    "params_ravelli_air_rds": (
        "signature",
        False,
        ("FakeRavelliStove", ["air_rds"], "published"),
        "rrwwwr--r--",
        ("absolute", "numbers", None),
    ),
    "params_ravelli_ktr_air": (
        "signature",
        False,
        ("FakeRavelliStove", ["ktr_air"], "published"),
        "rrwwwr-----",
        ("absolute", "numbers", None),
    ),
    "params_ravelli_ktr_air_bldc": (
        "signature",
        False,
        ("FakeRavelliStove", ["ktr_air_bldc"], "published"),
        "rrwww------",
        ("absolute", None, None),
    ),
    "params_ravelli_ktr_hydro": (
        "signature",
        False,
        ("FakeRavelliStove", ["ktr_hydro"], "published"),
        "rrwrwr-w---",
        ("absolute", "numbers", None),
    ),
    "params_generic": ("fallback", True, None, "rrrr-------", (None, None, None)),
    "registers_generic": ("fallback", True, None, "rrrr-------", (None, None, None)),
    "thermorossi": (
        "signature",
        False,
        ("FakeRegistersStove", [], "synthetic"),
        "rrwwwrw-w--",
        ("register", "bits", "power_off"),
    ),
}
_LETTER = {"read": "r", "write": "w", None: "-"}


def _summary(entry):
    state = entry["integration"]
    functions = state["functions"]
    fake = state["fake_module"]
    return (
        state["recognition"],
        state["read_only"],
        None if fake is None else (fake["class"], fake["args"], fake["frames"]),
        "".join(_LETTER[functions[name]["access"]] for name in FUNCTIONS),
        tuple(
            functions[name]["form"] for name in ("on_off", "alarms", "alarm_clearing")
        ),
    )


def test_integration_state_of_every_profile_is_frozen():
    entries = {p["name"]: p for d in catalog()["dialects"] for p in d["profiles"]}
    assert {name: _summary(entry) for name, entry in entries.items()} == _FROZEN


def test_integration_state_agrees_with_the_profile_fields():
    for dialect in catalog()["dialects"]:
        for entry in dialect["profiles"]:
            state = entry["integration"]
            assert state["read_only"] is not entry["writable"]
            assert state["verified_on"] == entry["verified_on"]
            accesses = {f["access"] for f in state["functions"].values()}
            # A profile that only reads never lists a write.
            if state["read_only"]:
                assert "write" not in accesses


def test_only_the_invicta_and_micronova_maps_are_verified():
    verified = {
        p["name"]: p["integration"]["verified_on"]
        for d in catalog()["dialects"]
        for p in d["profiles"]
        if p["integration"]["verified_on"]
    }
    assert verified == {
        "params_model1": "Invicta Fontica 8, module firmware 0.42",
        "ram_eep_micronova": (
            "the aiopelletstove 1.x author's stove (model not documented)"
        ),
    }


@pytest.mark.parametrize("name", sorted(FAKE_MODULES))
def test_each_fake_module_is_read_with_its_profile(name):
    profile = PROFILES[name]
    fake = FAKE_MODULES[name].build()
    dialect = DIALECTS[profile.dialect]
    answer = fake.registers_answer(dialect.detection_category)
    # Nothing in an answer tells that ram_eep_micronova is the right map.
    expected = "ram_eep_generic" if name == "ram_eep_micronova" else name
    assert dialect.select_profile(answer).name == expected


def test_every_profile_but_the_fallbacks_has_a_fake_module():
    fallbacks = {dialect.fallback.name for dialect in DIALECTS.values()}
    assert set(PROFILES) - set(FAKE_MODULES) == fallbacks


def test_every_dialect_has_a_read_only_fallback():
    for dialect in DIALECTS.values():
        assert dialect.profiles[-1] is dialect.fallback
        assert not dialect.fallback.writable
        assert dialect.fallback.power is None
        assert dialect.fallback.experimental


def test_label_of_a_fake_module():
    assert FAKE_MODULES["params_ravelli_ktr_air"].label == (
        'FakeRavelliStove("ktr_air")'
    )
