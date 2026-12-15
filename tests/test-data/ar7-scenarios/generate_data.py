# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "pandas>=2.2",
#   "pooch>=1.8",
#   "pyarrow",
# ]
# ///
"""
Generate AR7 emissions and global concentration projections from CMIP7.

The source is CMIP7 ScenarioMIP GHG Forcing version 1.1.0 from Zenodo
(https://doi.org/10.5281/zenodo.19243739, CC-BY-4.0). The script downloads
the complete-emissions, fossil/biosphere-split and annual-means archives,
verifies their published checksums and writes separate emissions and
concentration CSVs for each selected scenario.

This script intentionally has no CICERO-SCM-specific conversion. Its output
is the canonical AR7 input accepted by openscm-runner. The existing
`CiceroAR7ScenarioAdapter` performs model-specific translation.

Run from this directory with:

    uv run --script generate_data.py

Use `--scenario-code` to generate one scenario rather than all seven.
"""

from __future__ import annotations

import argparse
import hashlib
import tarfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
ZENODO_RECORD_ID = "19243739"
ZENODO_DOI = "10.5281/zenodo.19243739"
ZENODO_FILE_BASE = f"https://zenodo.org/api/records/{ZENODO_RECORD_ID}/files"

COMPLETE_ARCHIVE = "data--interim--complete-emissions.tar.gz"
SPLIT_ARCHIVE = "data--interim--fossil-biosphere-split.tar.gz"
CONCENTRATION_ARCHIVE = "data--interim--annual-means.tar.gz"
ARCHIVES = {
    COMPLETE_ARCHIVE: "37195a11f58b43064fc44f16b9b64783",
    SPLIT_ARCHIVE: "6a500f499d67615593b498ab34db05ef",
    CONCENTRATION_ARCHIVE: "0826866de50553b71c7eebd8e78dab58",
}
SPLIT_MEMBER = (
    "data/interim/fossil-biosphere-split/fossil-bio-split-markers.feather"
)

INDEX_COLUMNS = ["model", "scenario", "region", "variable", "unit"]
FIRST_YEAR = 2023
LAST_YEAR_MAX = 2500
CO2_VARIABLES = {
    "Emissions|CO2|Fossil",
    "Emissions|CO2|Biosphere",
}


@dataclass(frozen=True)
class Cmip7Marker:
    """Source identity for one CMIP7 ScenarioMIP scenario."""

    model: str
    scenario: str

    @property
    def complete_emissions_member(self) -> str:
        """Archive member containing this marker's complete emissions."""
        stem = f"{self.scenario}_{self.model}".replace(" ", "_").replace(".", "-")
        return f"data/interim/complete-emissions/{stem}.feather"


SCENARIOS = {
    "vl": Cmip7Marker("REMIND-MAgPIE 3.5-4.11", "SSP1 - Very Low Emissions"),
    "ln": Cmip7Marker("AIM 3.0", "SSP2 - Low Overshoot_a"),
    "l": Cmip7Marker("MESSAGEix-GLOBIOM-GAINS 2.1-M-R12", "SSP2 - Low Emissions"),
    "ml": Cmip7Marker("COFFEE 1.6", "SSP2 - Medium-Low Emissions"),
    "m": Cmip7Marker("IMAGE 3.4", "SSP2 - Medium Emissions"),
    "hl": Cmip7Marker("WITCH 6.0", "SSP5 - Medium-Low Emissions_a"),
    "h": Cmip7Marker("GCAM 8s", "SSP3 - High Emissions"),
}

CONCENTRATION_METHODS = {
    "gradient-aware-harmonisation": (
        "ch4", "co2", "hfc134a", "hfc152a", "hfc23", "hfc245fa", "hfc32",
        "hfc365mfc", "n2o",
    ),
    "one-box": (
        "c2f6", "c3f8", "c4f10", "c5f12", "c6f14", "c7f16", "c8f18",
        "cc4f8", "cf4", "ch2cl2", "chcl3", "hfc125", "hfc143a",
        "hfc227ea", "hfc236fa", "hfc4310mee", "nf3", "sf6", "so2f2",
    ),
    "single-concentration-projection": (
        "ccl4", "cfc113", "cfc114", "cfc115", "cfc11", "cfc12", "ch3br",
        "ch3ccl3", "ch3cl", "halon1202", "halon1211", "halon1301",
        "halon2402", "hcfc141b", "hcfc142b", "hcfc22",
    ),
}
CONCENTRATION_FIRST_YEAR = 2022
CONCENTRATION_LAST_YEAR = 2500

# Keep this equal to openscm_runner.ar_scenarios.inputs
# AR7_SCENARIO_EMISSIONS_VARIABLES. The generation script deliberately does
# not import openscm_runner, so generated inputs remain independently useful.
AR7_VARIABLES = frozenset(
    {
        "Emissions|CO2|Biosphere",
        "Emissions|CO2|Fossil",
        "Emissions|BC",
        "Emissions|CH4",
        "Emissions|CO",
        "Emissions|N2O",
        "Emissions|NH3",
        "Emissions|NMVOC",
        "Emissions|NOx",
        "Emissions|OC",
        "Emissions|SOx",
        "Emissions|C2F6",
        "Emissions|C6F14",
        "Emissions|CF4",
        "Emissions|SF6",
        "Emissions|HFC125",
        "Emissions|HFC134a",
        "Emissions|HFC143a",
        "Emissions|HFC227ea",
        "Emissions|HFC23",
        "Emissions|HFC245fa",
        "Emissions|HFC32",
        "Emissions|HFC4310mee",
        "Emissions|CCl4",
        "Emissions|CFC11",
        "Emissions|CFC113",
        "Emissions|CFC114",
        "Emissions|CFC115",
        "Emissions|CFC12",
        "Emissions|CH3CCl3",
        "Emissions|HCFC141b",
        "Emissions|HCFC142b",
        "Emissions|HCFC22",
        "Emissions|Halon1211",
        "Emissions|Halon1301",
        "Emissions|Halon2402",
        "Emissions|C3F8",
        "Emissions|C4F10",
        "Emissions|C5F12",
        "Emissions|C7F16",
        "Emissions|C8F18",
        "Emissions|cC4F8",
        "Emissions|SO2F2",
        "Emissions|HFC236fa",
        "Emissions|HFC152a",
        "Emissions|HFC365mfc",
        "Emissions|CH2Cl2",
        "Emissions|CHCl3",
        "Emissions|CH3Br",
        "Emissions|CH3Cl",
        "Emissions|NF3",
    }
)


def file_sha256(path: Path) -> str:
    """Return a file's SHA-256 digest."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download_archive(name: str, cache_dir: Path) -> Path:
    """Download one Zenodo archive once and verify its published MD5."""
    try:
        expected = ARCHIVES[name]
    except KeyError as exc:
        raise ValueError(f"Unknown CMIP7 archive {name!r}") from exc

    # Lazy imports keep pure transformation tests independent of pyarrow/pooch.
    import pooch  # noqa: PLC0415

    path = pooch.retrieve(
        f"{ZENODO_FILE_BASE}/{name}/content",
        known_hash=f"md5:{expected}",
        fname=name,
        path=cache_dir,
        downloader=pooch.HTTPDownloader(timeout=60),
    )
    return Path(path)


def _read_feather_member(
    tar: tarfile.TarFile, archive: Path, member: str
) -> pd.DataFrame:
    try:
        extracted = tar.extractfile(member)
    except KeyError as exc:
        raise KeyError(f"{member!r} not found in {archive.name}") from exc
    if extracted is None:
        raise KeyError(f"{member!r} in {archive.name} is not a file")
    try:
        return pd.read_feather(extracted)
    except ImportError as exc:
        raise ImportError(
            "Reading CMIP7 scenario inputs requires pyarrow; "
            "run this script with its PEP 723 dependencies"
        ) from exc


def read_feather_member(archive: Path, member: str) -> pd.DataFrame:
    """Read one Feather member without extracting the whole archive."""
    with tarfile.open(archive, "r:gz") as tar:
        return _read_feather_member(tar, archive, member)


def _flat_frame(frame: pd.DataFrame, *, regionless_world: bool = False) -> pd.DataFrame:
    flat = frame.reset_index(drop=isinstance(frame.index, pd.RangeIndex))
    flat = flat.rename(
        columns=lambda value: (
            int(value) if isinstance(value, str) and value.isdigit() else value
        )
    )
    if regionless_world and "region" not in flat.columns:
        flat["region"] = "World"
    missing = set(INDEX_COLUMNS) - set(flat.columns)
    if missing:
        raise ValueError(f"CMIP7 source is missing metadata columns {sorted(missing)}")
    years = [column for column in flat.columns if isinstance(column, (int, np.integer))]
    if not years or any(right != left + 1 for left, right in zip(years, years[1:])):
        raise ValueError("CMIP7 source years must be increasing and consecutive")
    return flat.loc[:, [*INDEX_COLUMNS, *years]]


def _marker_rows(
    frame: pd.DataFrame, marker: Cmip7Marker, *, regionless_world: bool = False
) -> pd.DataFrame:
    flat = _flat_frame(frame, regionless_world=regionless_world)
    selected = flat.loc[
        (flat["model"] == marker.model)
        & (flat["scenario"] == marker.scenario)
        & (flat["region"] == "World")
    ]
    if selected.empty:
        raise ValueError(
            f"No World CMIP7 source rows for {marker.model} / {marker.scenario}"
        )
    return selected


def _require_variables(frame: pd.DataFrame, variables: frozenset[str]) -> None:
    found = set(frame["variable"])
    missing = variables - found
    if missing:
        raise ValueError(f"CMIP7 source is missing variables: {sorted(missing)}")


def build_ar7_scenario(
    complete: pd.DataFrame,
    split: pd.DataFrame,
    marker: Cmip7Marker,
) -> pd.DataFrame:
    """Build one canonical 51-variable AR7 scenario dataframe."""
    complete_rows = _marker_rows(complete, marker)
    split_rows = _marker_rows(split, marker, regionless_world=True)
    complete_variables = AR7_VARIABLES - CO2_VARIABLES
    _require_variables(complete_rows, complete_variables)
    _require_variables(split_rows, CO2_VARIABLES)

    complete_selected = complete_rows.loc[
        complete_rows["variable"].isin(complete_variables)
    ]
    split_selected = split_rows.loc[split_rows["variable"].isin(CO2_VARIABLES)]
    complete_duplicates = complete_selected["variable"].duplicated()
    split_duplicates = split_selected["variable"].duplicated()
    if complete_duplicates.any() or split_duplicates.any():
        duplicate_variables = pd.concat(
            [
                complete_selected.loc[complete_duplicates, "variable"],
                split_selected.loc[split_duplicates, "variable"],
            ]
        )
        raise ValueError(
            "Duplicate CMIP7 source variables: "
            f"{sorted(duplicate_variables.unique())}"
        )
    canonical = pd.concat([split_selected, complete_selected], ignore_index=True)

    complete_years = [
        int(column)
        for column in canonical.columns
        if isinstance(column, (int, np.integer))
    ]
    if FIRST_YEAR not in complete_years:
        raise ValueError(f"CMIP7 source does not contain required year {FIRST_YEAR}")
    selected_years = [
        year for year in complete_years if FIRST_YEAR <= year <= LAST_YEAR_MAX
    ]
    if not selected_years or selected_years[-1] < FIRST_YEAR:
        raise ValueError("CMIP7 source has no AR7 scenario years")
    canonical = canonical.loc[:, [*INDEX_COLUMNS, *selected_years]]

    if set(canonical["variable"]) != AR7_VARIABLES:
        raise ValueError("CMIP7 selection did not produce the 51 canonical variables")
    numeric = canonical.loc[:, selected_years].apply(pd.to_numeric, errors="raise")
    if not np.isfinite(numeric.to_numpy(dtype=float)).all():
        raise ValueError("CMIP7 scenario emissions must be finite")
    if (canonical["unit"].astype(str) == "").any():
        raise ValueError("CMIP7 scenario units must be non-empty")
    canonical.loc[:, selected_years] = numeric

    result = canonical.set_index(INDEX_COLUMNS).sort_index()
    result.columns = pd.Index(selected_years, dtype="int64")
    if result.index.has_duplicates:
        raise ValueError("Canonical AR7 scenario contains duplicate timeseries")
    return result


def generate_scenario(
    code: str,
    complete: pd.DataFrame,
    split: pd.DataFrame,
    output_dir: Path,
) -> Path:
    """Build and write one canonical AR7 scenario CSV."""
    try:
        marker = SCENARIOS[code]
    except KeyError as exc:
        raise ValueError(f"Unknown CMIP7 scenario code {code!r}") from exc
    result = build_ar7_scenario(complete, split, marker)
    destination = output_dir / f"ar7-{code}.csv"
    temporary = destination.with_suffix(".csv.tmp")
    result.to_csv(temporary)
    temporary.replace(destination)
    return destination


def load_sources(cache_dir: Path) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Download/load complete scenario tables and the shared CO2 split table."""
    complete_archive = download_archive(COMPLETE_ARCHIVE, cache_dir)
    split_archive = download_archive(SPLIT_ARCHIVE, cache_dir)
    complete = {
        code: read_feather_member(complete_archive, marker.complete_emissions_member)
        for code, marker in SCENARIOS.items()
    }
    split = read_feather_member(split_archive, SPLIT_MEMBER)
    return complete, split


def load_concentrations(cache_dir: Path) -> dict[tuple[str, str], pd.DataFrame]:
    """Load the published production annual-mean concentration series."""
    archive = download_archive(CONCENTRATION_ARCHIVE, cache_dir)
    frames = {}
    with tarfile.open(archive, "r:gz") as tar:
        for method, gases in CONCENTRATION_METHODS.items():
            for gas in gases:
                member = f"data/interim/annual-means/{method}_{gas}_annual-mean.feather"
                frames[(method, gas)] = _read_feather_member(tar, archive, member)
    return frames


def build_concentrations(
    frames: dict[tuple[str, str], pd.DataFrame], code: str
) -> pd.DataFrame:
    """Select one scenario's published global annual-mean concentrations."""
    if code not in SCENARIOS:
        raise ValueError(f"Unknown CMIP7 scenario code {code!r}")
    expected = {
        (method, gas)
        for method, gases in CONCENTRATION_METHODS.items()
        for gas in gases
    }
    if set(frames) != expected:
        raise ValueError(
            "Concentration source members do not match the production selection: "
            f"missing {sorted(expected - set(frames))}, "
            f"unexpected {sorted(set(frames) - expected)}"
        )
    years = list(range(CONCENTRATION_FIRST_YEAR, CONCENTRATION_LAST_YEAR + 1))
    selected = []
    for (method, gas), frame in sorted(frames.items()):
        flat = frame.reset_index(drop=isinstance(frame.index, pd.RangeIndex))
        flat = flat.rename(
            columns=lambda value: (
                int(value) if isinstance(value, str) and value.isdigit() else value
            )
        )
        if not flat.columns.is_unique:
            raise ValueError(f"Concentration {gas} has duplicate columns")
        missing = {"ghg", "unit", "scenario", *years} - set(flat.columns)
        if missing:
            raise ValueError(
                f"Concentration {gas} missing columns: {sorted(missing, key=str)}"
            )
        source_scenario = "all" if method == "single-concentration-projection" else code
        rows = flat.loc[
            (flat["ghg"] == gas) & (flat["scenario"] == source_scenario)
        ].copy()
        if len(rows) != 1:
            raise ValueError(
                f"Expected one concentration series for {gas}/{source_scenario}, "
                f"found {len(rows)}"
            )
        if not rows["unit"].map(
            lambda value: isinstance(value, str) and bool(value)
        ).all():
            raise ValueError(f"Concentration {gas} must have a non-empty unit")
        numeric = rows.loc[:, years].apply(pd.to_numeric, errors="raise")
        if not np.isfinite(numeric.to_numpy(dtype=float)).all():
            raise ValueError(f"Concentration {gas} values must be finite")
        rows.loc[:, years] = numeric
        rows["source_scenario"] = source_scenario
        rows["scenario"] = code
        rows["region"] = "World"
        rows["method"] = method
        columns = ["scenario", "source_scenario", "region", "ghg", "unit", "method"]
        selected.append(rows.loc[:, [*columns, *years]])
    return pd.concat(selected, ignore_index=True).set_index(
        ["scenario", "source_scenario", "region", "ghg", "unit", "method"]
    ).sort_index()


def generate_concentrations(
    code: str, frames: dict[tuple[str, str], pd.DataFrame], output_dir: Path
) -> Path:
    """Write one scenario's concentration projections atomically."""
    result = build_concentrations(frames, code)
    destination = output_dir / f"ar7-{code}-concentrations.csv"
    temporary = destination.with_suffix(".csv.tmp")
    result.to_csv(temporary)
    temporary.replace(destination)
    return destination


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument(
        "--scenario-code",
        choices=sorted(SCENARIOS),
        action="append",
        help="Scenario code to generate; repeatable (default: all)",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Download cache (default: OS cache for openscm-runner)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Generate canonical AR7 scenario CSVs."""
    args = parse_args(argv)
    if args.cache_dir is None:
        import pooch  # noqa: PLC0415

        cache_dir = Path(pooch.os_cache("openscm-runner")) / "cmip7-scenariomip"
    else:
        cache_dir = args.cache_dir
    cache_dir.mkdir(parents=True, exist_ok=True)

    complete, split = load_sources(cache_dir)
    concentrations = load_concentrations(cache_dir)
    for code in args.scenario_code or sorted(SCENARIOS):
        path = generate_scenario(code, complete[code], split, HERE)
        print(f"Wrote {path} (sha256: {file_sha256(path)})")
        path = generate_concentrations(code, concentrations, HERE)
        print(f"Wrote {path} (sha256: {file_sha256(path)})")


if __name__ == "__main__":
    main()
