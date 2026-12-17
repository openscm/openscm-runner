"""Filter independently generated CICERO-SCM reference outputs."""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
import os
from pathlib import Path
import tempfile

HERE = Path(__file__).parent
MEMBER = "_30_6927"
SOURCES = {
    "L": (
        "esm-allGHG-scen7-L_ar7_natforc_draw_ipcc_metric_reweighted_500.csv",
        "3c92f743a4afac9dbc081b3f4c57f13bd8fe5cf535322abaf2464e42a2bf8ef0",
    ),
    "H": (
        "esm-allGHG-scen7-H_ar7_natforc_draw_ipcc_metric_reweighted_500.csv",
        "4d536fb4ac8a7ddbeba2027a1071aa8a55abb733ab5e8d96976126b72cfb4b3b",
    ),
}
HISTORICAL_SOURCE = (
    "esm-allGHG-hist_ar7_natforc_draw_ipcc_metric_reweighted_500.csv",
    "6540dad2fe8790f776578e6f2a6a119a340ae699d6cb43ca045b74d2f9d7d127",
)
VARIABLES = {
    "Surface Air Temperature Change": "K",
    "Surface Air Ocean Blended Temperature Change": "K",
    "Effective Radiative Forcing|Anthropogenic": "W/m^2",
    "Atmospheric Concentrations|CO2": "ppm",
    "Effective Radiative Forcing|Anthropogenic|Aerosol": "W/m^2",
    "Heat Content|Ocean": "ZJ",
    "Atmospheric Concentrations|CH4": "ppb",
    "Heat Uptake": "ZJ / yr",
    "Effective Radiative Forcing|Anthropogenic|CO2": "W/m^2",
    "Effective Radiative Forcing|Greenhouse Gases": "W/m^2",
    "Atmospheric Concentrations|N2O": "ppb",
    "Effective Radiative Forcing|Anthropogenic|CH4": "W/m^2",
    "Effective Radiative Forcing|Anthropogenic|N2O": "W/m^2",
    "Effective Radiative Forcing|Anthropogenic|Ozone|Tropospheric Contribution": "W/m^2",
}
HISTORICAL_EXTRA_VARIABLES = {
    (
        "Effective Radiative Forcing|Anthropogenic|Aerosol|Aerosol-cloud Interactions"
    ): "W/m^2",
    (
        "Effective Radiative Forcing|Anthropogenic|Aerosol|Aerosol-radiation Interactions"
    ): "W/m^2",
    (
        "Effective Radiative Forcing|Anthropogenic|Aerosol|"
        "Aerosol-radiation Interactions|BC"
    ): "W/m^2",
    (
        "Effective Radiative Forcing|Anthropogenic|Aerosol|"
        "Aerosol-radiation Interactions|OC"
    ): "W/m^2",
    (
        "Effective Radiative Forcing|Anthropogenic|Aerosol|"
        "Aerosol-radiation Interactions|Sulfate"
    ): "W/m^2",
}
METADATA = ["climate_model", "model", "run_id", "scenario", "region", "variable", "unit"]
YEARS = [str(year) for year in range(2023, 2501)]
HISTORICAL_YEARS = [str(year) for year in range(1750, 2024)]


def filter_source(
    path: Path, scenario_code: str, expected_sha256: str
) -> list[dict[str, str]]:
    """Select the specified member and variables without changing values."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected_sha256:
        raise ValueError(f"Reference source SHA-256 mismatch: {path}")

    historical = scenario_code == "historical"
    scenario = (
        "esm-allGHG-hist" if historical else f"esm-allGHG-scen7-{scenario_code}"
    )
    years = HISTORICAL_YEARS if historical else YEARS
    variables = {**VARIABLES, **HISTORICAL_EXTRA_VARIABLES} if historical else VARIABLES
    selected: dict[str, dict[str, str]] = {}
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if (
            reader.fieldnames is None
            or len(reader.fieldnames) != len(set(reader.fieldnames))
            or not set([*METADATA, *years]).issubset(reader.fieldnames)
        ):
            raise ValueError(f"Reference source missing or duplicate columns: {path}")
        for row in reader:
            variable = row["variable"]
            if row["run_id"] != MEMBER or variable not in variables:
                continue
            if variable in selected:
                raise ValueError(f"Duplicate reference series: {scenario}, {variable}")
            if (
                row["model"] != scenario
                or row["scenario"] != scenario
                or row["region"] != "World"
                or row["climate_model"] != "CICERO-SCM-PY"
                or row["unit"] != variables[variable]
            ):
                raise ValueError(f"Invalid reference metadata: {scenario}, {variable}")
            if any(not math.isfinite(float(row[year])) for year in years):
                raise ValueError(f"Non-finite reference value: {scenario}, {variable}")
            selected[variable] = {key: row[key] for key in [*METADATA, *years]}

    missing = variables.keys() - selected.keys()
    if missing:
        raise ValueError(f"Missing reference series for {scenario}: {sorted(missing)}")
    return [selected[variable] for variable in variables]


def _write_reference(
    rows: list[dict[str, str]], destination: Path, years: list[str]
) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=destination.parent, delete=False
    )
    temporary_path = Path(temporary.name)
    try:
        with temporary:
            writer = csv.DictWriter(
                temporary, fieldnames=[*METADATA, *years], lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def generate_reference(source_dir: Path, destination: Path) -> None:
    """Write the selected independent scenario outputs after validating both sources."""
    rows = []
    for code, (filename, expected_sha256) in SOURCES.items():
        rows.extend(filter_source(source_dir / filename, code, expected_sha256))
    _write_reference(rows, destination, YEARS)


def generate_historical_reference(source_dir: Path, destination: Path) -> None:
    """Write independent historical output and aerosol component diagnostics."""
    filename, expected_sha256 = HISTORICAL_SOURCE
    rows = filter_source(source_dir / filename, "historical", expected_sha256)
    _write_reference(rows, destination, HISTORICAL_YEARS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--historical", action="store_true")
    args = parser.parse_args()
    if args.historical:
        destination = (
            args.output or HERE.parent / "ar7-historical" / "expected-output.csv"
        )
        generate_historical_reference(args.source_dir, destination)
    else:
        generate_reference(args.source_dir, args.output or HERE / "expected-output.csv")


if __name__ == "__main__":
    main()
