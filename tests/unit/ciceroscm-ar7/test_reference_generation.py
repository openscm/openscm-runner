"""Offline tests for filtering independent CICERO reference outputs."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.ciceroscm
SCRIPT = (
    Path(__file__).parents[2]
    / "acceptance"
    / "ciceroscm-ar7"
    / "data"
    / "ar7-scenario"
    / "generate_data.py"
)
SPEC = importlib.util.spec_from_file_location("generate_cicero_reference", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
generator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generator)


@pytest.fixture
def source(monkeypatch, tmp_path):
    monkeypatch.setattr(generator, "YEARS", ["2023", "2024"])
    monkeypatch.setattr(generator, "VARIABLES", {"Temperature": "K"})
    path = tmp_path / "source.csv"
    row = {
        "climate_model": "CICERO-SCM-PY",
        "model": "esm-allGHG-scen7-L",
        "run_id": "_30_6927",
        "scenario": "esm-allGHG-scen7-L",
        "region": "World",
        "variable": "Temperature",
        "unit": "K",
        "2023": "1.234567890123",
        "2024": "2e-15",
    }

    def write(rows):
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=[*generator.METADATA, *generator.YEARS]
            )
            writer.writeheader()
            writer.writerows(rows)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    return path, row, write


def test_filter_reference_preserves_values_and_selects_member(source):
    path, row, write = source
    other = {**row, "run_id": "other", "2023": "9"}
    checksum = write([other, row])

    assert generator.filter_source(path, "L", checksum) == [row]


def test_filter_historical_reference_selects_historical_years(source, monkeypatch):
    path, row, write = source
    monkeypatch.setattr(generator, "HISTORICAL_YEARS", ["2023", "2024"])
    monkeypatch.setattr(generator, "HISTORICAL_EXTRA_VARIABLES", {})
    historical = {**row, "model": "esm-allGHG-hist", "scenario": "esm-allGHG-hist"}
    checksum = write([historical])

    assert generator.filter_source(path, "historical", checksum) == [historical]


@pytest.mark.parametrize(
    "damage", ["hash", "duplicate", "missing", "unit", "metadata", "nan"]
)
def test_filter_reference_rejects_invalid_source(source, damage):
    path, row, write = source
    rows = [row]
    if damage == "duplicate":
        rows = [row, row]
    elif damage == "missing":
        rows = [{**row, "run_id": "other"}]
    elif damage == "unit":
        rows = [{**row, "unit": "ppm"}]
    elif damage == "metadata":
        rows = [{**row, "region": "not World"}]
    elif damage == "nan":
        rows = [{**row, "2024": "nan"}]
    checksum = write(rows)
    if damage == "hash":
        checksum = "0" * 64

    with pytest.raises(ValueError):
        generator.filter_source(path, "L", checksum)


def test_invalid_second_source_does_not_replace_reference(source, monkeypatch):
    path, row, write = source
    checksum = write([row])
    monkeypatch.setattr(
        generator,
        "SOURCES",
        {"L": (path.name, checksum), "H": (path.name, checksum)},
    )
    destination = path.parent / "expected-output.csv"
    destination.write_text("existing reference", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid reference metadata"):
        generator.generate_reference(path.parent, destination)

    assert destination.read_text(encoding="utf-8") == "existing reference"
