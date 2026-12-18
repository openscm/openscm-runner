# /// script
# requires-python = "==3.13.*"
# dependencies = [
#   "fair==2.2.5",
#   "pandas",
#   "pooch",
# ]
#
# [tool.uv]
# # Resolve as of the day the data was generated, so the lock file is reproducible
# exclude-newer = "2026-12-18T00:00:00Z"
# ///
"""
Generate the acceptance data for the FaIR v2 adapter for AR7 scenarios

`FaIRV2AdapterAR7Scenario`, with FaIR v2.2.5
and the fair-calibrate v1.5.0 calibration (Zenodo record 17392386),
for the first `N_MEMBERS` members of the calibration,
run deterministically (this directory, the adapter's default)
and with FaIR's stochastic mode (`../ar7-scenario-stochastic`, see `CASES`).
We generate both in this one script so they can't get out of sync
and the only difference between them is obvious.

Runs FaIR directly, with FaIR's own API
(in particular, FaIR reads the emissions with its own `fill_from_pandas`),
so it is an independent route to the adapter's answer.
This script must never import `openscm_runner`.

The setup is the one the adapter documents
(see `openscm_runner.adapters.fair_v2`):

- the run starts in 1750 from FaIR's pre-industrial state
- 1750 to the year before the scenario starts are
  the history published with the calibration,
  then the scenario (the AR6 test scenario from 2023, without Halon1202)
- methane lifetime with FaIR's `thornhill2021` method
- members run deterministically (`stochastic_run` switched off),
  or, in the stochastic case, as the calibration sets them up
  (`stochastic_run` on, with each member's seed)
- solar and volcanic forcing are the calibration's,
  scaled by each member's `forcing_scale`
- the value for year y is FaIR's state at timebound y (1 January)

Run from this directory with `uv run --script generate_data.py`
(the environment is locked in `generate_data.py.lock`).
The calibration's files are downloaded from Zenodo (hashes pinned below)
into the same cache directory the adapter uses.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    import fair

HERE = Path(__file__).parent
SHARED_INPUT_FILE = (
    HERE.parents[3]
    / "test-data"
    / "ar6-scenarios"
    / "ar6-aim-cge-2-2-en-npi2020-900f.csv"
)
INDEX_COLUMNS = ["model", "scenario", "region", "variable", "unit"]

# AR7 scenarios start in 2023
SCENARIO_FIRST_YEAR = 2023
# Not an AR7 scenario input (and not a species in the calibration)
DROPPED_INPUTS = ("Emissions|Halon1202",)

ZENODO_URL = "https://zenodo.org/api/records/17392386/files/{name}/content"
# fair-calibrate v1.5.0's files on Zenodo: file name, md5
CALIBRATION_FILES = {
    "calibrated_constrained_parameters.csv": "41611d96828bb3f9f593e40a4dd2da4e",
    "species_configs_properties.csv": "1014ee75660f2094b755b4bea2a93877",
    "solar_forcing_timebounds.csv": "b25b1dd79bc027c1cad4389997edc5a7",
    "volcanic_forcing_timebounds.csv": "3cf4e9515032c1694873baf8f61b91c5",
    "historical_emissions_1750-2023_cmip7.csv": "26285c316c719d11e8da0175ee61a5be",
}
PRESCRIBED_FORCING_FILES = {
    "Solar": "solar_forcing_timebounds.csv",
    "Volcanic": "volcanic_forcing_timebounds.csv",
}

START_YEAR = 1750
N_MEMBERS = 5

# Directory (next to this one): whether to run in FaIR's stochastic mode
CASES = {"ar7-scenario": False, "ar7-scenario-stochastic": True}
SCENARIO = "experiment"
SIGNIFICANT_FIGURES = 6
# Years to save the expected output for
# (checking every year doesn't add much, this saves a lot of space)
OUTPUT_YEARS = [2023, 2024, 2025, *range(2030, 2100 + 1, 10)]

# Our names (without "Emissions|") which aren't FaIR's species names
# with a hyphen between the letters and the numbers
# (e.g. "CFC11" is "CFC-11", "HFC4310mee" is "HFC-4310mee")
EMISSIONS_RENAMING = {
    "CO2|Fossil": "CO2 FFI",
    "CO2|Biosphere": "CO2 AFOLU",
    "NMVOC": "VOC",
    "SOx": "Sulfur",
    "cC4F8": "c-C4F8",
}
HYPHENATED = re.compile(r"^(CFC|HCFC|HFC|Halon)(\d.*)$")

# Unit spellings in the calibration's history which differ from FaIR's
UNIT_SPELLINGS = {"kt HFC4310/yr": "kt HFC4310mee/yr"}
MASS_PREFIXES_IN_MT = {"kt": 1e-3, "Mt": 1.0, "Gt": 1e3}

MONTREAL_GASES = (
    "CFC-11",
    "CFC-12",
    "CFC-113",
    "CFC-114",
    "CFC-115",
    "HCFC-22",
    "HCFC-141b",
    "HCFC-142b",
    "CCl4",
    "CHCl3",
    "CH2Cl2",
    "CH3Cl",
    "CH3CCl3",
    "CH3Br",
    "Halon-1211",
    "Halon-1301",
    "Halon-2402",
)
F_GASES = (
    "CF4",
    "C2F6",
    "C3F8",
    "c-C4F8",
    "C4F10",
    "C5F12",
    "C6F14",
    "C7F16",
    "C8F18",
    "NF3",
    "SF6",
    "SO2F2",
    "HFC-125",
    "HFC-134a",
    "HFC-143a",
    "HFC-152a",
    "HFC-227ea",
    "HFC-23",
    "HFC-236fa",
    "HFC-245fa",
    "HFC-32",
    "HFC-365mfc",
    "HFC-4310mee",
)
AEROSOLS = ("Aerosol-radiation interactions", "Aerosol-cloud interactions")

# Our output variable: (unit, species whose forcing is summed)
FORCING_OUTPUTS = {
    "Effective Radiative Forcing|Greenhouse Gases": (
        "W/m^2",
        ("CO2", "CH4", "N2O", *MONTREAL_GASES, *F_GASES),
    ),
    "Effective Radiative Forcing|Anthropogenic|CO2": ("W/m^2", ("CO2",)),
    "Effective Radiative Forcing|Anthropogenic|CH4": ("W/m^2", ("CH4",)),
    "Effective Radiative Forcing|Anthropogenic|N2O": ("W/m^2", ("N2O",)),
    "Effective Radiative Forcing|Anthropogenic|F-Gases": ("W/m^2", F_GASES),
    "Effective Radiative Forcing|Anthropogenic|Land-use Change": (
        "W/m^2",
        ("Land use",),
    ),
    "Effective Radiative Forcing|Anthropogenic|Ozone": ("W/m^2", ("Ozone",)),
    "Effective Radiative Forcing|Anthropogenic|Aerosol": ("W/m^2", AEROSOLS),
    "Effective Radiative Forcing|Solar": ("W/m^2", ("Solar",)),
    "Effective Radiative Forcing|Volcanic": ("W/m^2", ("Volcanic",)),
}
# Our output variable: (unit, species)
CONCENTRATION_OUTPUTS = {
    "Atmospheric Concentrations|CO2": ("ppm", "CO2"),
    "Atmospheric Concentrations|CH4": ("ppb", "CH4"),
    "Atmospheric Concentrations|N2O": ("ppb", "N2O"),
}


def get_calibration_files() -> dict[str, Path]:
    """Download the calibration's files (or get them from the cache)"""
    import pooch  # noqa: PLC0415

    fetcher = pooch.create(
        path=Path(pooch.os_cache("openscm-runner"))
        / "fair-v2"
        / "fair-calibrate-v1.5.0",
        base_url="",
        registry={name: f"md5:{md5}" for name, md5 in CALIBRATION_FILES.items()},
        urls={name: ZENODO_URL.format(name=name) for name in CALIBRATION_FILES},
        retry_if_failed=3,
    )

    return {name: Path(fetcher.fetch(name)) for name in CALIBRATION_FILES}


def load_inputs() -> pd.DataFrame:
    """Load the AR7 scenario input: the shared AR6 test scenario from 2023"""
    inputs = pd.read_csv(SHARED_INPUT_FILE).set_index(INDEX_COLUMNS)
    inputs.columns = inputs.columns.astype(int)
    inputs = inputs.loc[
        ~inputs.index.get_level_values("variable").isin(DROPPED_INPUTS),
        SCENARIO_FIRST_YEAR:,
    ]

    return inputs


def to_fair_species(variable: str) -> str:
    """Get FaIR's species name for one of our emissions variables"""
    name = variable.removeprefix("Emissions|")
    if name in EMISSIONS_RENAMING:
        return EMISSIONS_RENAMING[name]

    match = HYPHENATED.match(name)
    if match:
        return f"{match.group(1)}-{match.group(2)}"

    return name


def to_fair_units(
    values: pd.Series, unit: str, specie: str, desired_units: dict[str, str]
) -> pd.Series:
    """
    Convert to the unit FaIR wants, which only ever needs a different mass prefix

    FaIR's own conversion silently treats compounds it doesn't know as new,
    so we make sure that never happens.
    """
    unit = UNIT_SPELLINGS.get(unit, unit)
    prefix, rest = unit.split(" ")
    desired_prefix, desired_rest = desired_units[specie].split(" ")
    if rest != desired_rest:
        msg = f"{specie}: can't convert {unit} to {desired_units[specie]}"
        raise ValueError(msg)

    return values * MASS_PREFIXES_IN_MT[prefix] / MASS_PREFIXES_IN_MT[desired_prefix]


def make_fair_emissions(
    inputs: pd.DataFrame,
    history_file: Path,
    species: list[str],
    desired_units: dict[str, str],
) -> pd.DataFrame:
    """
    Make the emissions for FaIR (in `fill_from_pandas`'s format)

    The history before the scenario's first year, then the scenario,
    in FaIR's units, labelled with FaIR's timepoints (the middle of each year).
    """
    history = pd.read_csv(history_file).set_index(["variable", "unit"])
    history = history.drop(columns=["model", "scenario", "region"])
    history.columns = history.columns.astype(int)
    history = history.loc[:, : SCENARIO_FIRST_YEAR - 1]

    scenario = inputs.droplevel(["model", "scenario", "region"])

    rows = {}
    for (variable, unit), values in scenario.iterrows():
        specie = to_fair_species(variable)
        if specie not in species:
            msg = f"{variable} ({specie}) isn't a species in the calibration"
            raise ValueError(msg)

        (history_unit,) = history.loc[specie].index
        history_values = history.loc[(specie, history_unit)]
        rows[specie] = pd.concat(
            [
                to_fair_units(history_values, history_unit, specie, desired_units),
                to_fair_units(values, unit, specie, desired_units),
            ]
        )

    if set(rows) != set(species):
        msg = f"Species without emissions: {set(species) - set(rows)}"
        raise ValueError(msg)

    out = pd.DataFrame(rows).T
    if out.isna().any().any() or out.columns.tolist() != list(
        range(START_YEAR, scenario.columns.max() + 1)
    ):
        msg = "The emissions have gaps"
        raise ValueError(msg)

    # The value for year y is the total over year y, i.e. at timepoint y + 0.5
    out.columns = [str(y + 0.5) for y in out.columns]
    out.index.name = "variable"
    out = out.reset_index()
    out.insert(0, "scenario", SCENARIO)
    out.insert(1, "region", "World")
    out.insert(3, "unit", [desired_units[s] for s in out["variable"]])

    return out


def run_fair(
    inputs: pd.DataFrame,
    files: dict[str, Path],
    member_ids: list[int],
    *,
    stochastic: bool,
) -> fair.FAIR:
    """
    Run FaIR

    If `stochastic`, the members run as the calibration sets them up
    (in FaIR's stochastic mode, with each member's seed),
    otherwise deterministically.
    """
    import fair  # noqa: PLC0415
    from fair.interface import fill, initialise  # noqa: PLC0415
    from fair.io import read_properties  # noqa: PLC0415
    from fair.structure.units import desired_emissions_units  # noqa: PLC0415

    desired_units = dict(desired_emissions_units)
    end_year = int(inputs.columns.max())

    f = fair.FAIR(ch4_method="thornhill2021")
    f.define_time(START_YEAR, end_year + 1, 1)
    f.define_scenarios([SCENARIO])
    f.define_configs(member_ids)
    species, properties = read_properties(
        filename=files["species_configs_properties.csv"]
    )
    f.define_species(species, properties)
    f.allocate()
    f.fill_species_configs(filename=files["species_configs_properties.csv"])
    f.override_defaults(files["calibrated_constrained_parameters.csv"])
    if not f.climate_configs["stochastic_run"].all():
        msg = "Expected the calibration to set stochastic_run for every member"
        raise ValueError(msg)

    if not stochastic:
        f.climate_configs["stochastic_run"][:] = False

    initialise(f.concentration, f.species_configs["baseline_concentration"])
    initialise(f.forcing, 0)
    initialise(f.temperature, 0)
    initialise(f.cumulative_emissions, 0)
    initialise(f.airborne_emissions, 0)
    initialise(f.ocean_heat_content_change, 0)

    emission_species = [
        s for s in species if properties[s]["input_mode"] == "emissions"
    ]
    f.fill_from_pandas(
        "emissions",
        make_fair_emissions(
            inputs,
            files["historical_emissions_1750-2023_cmip7.csv"],
            emission_species,
            desired_units,
        ),
    )
    if dict(desired_emissions_units) != desired_units:
        msg = "FaIR changed its units: it didn't recognise a unit"
        raise ValueError(msg)

    parameters = pd.read_csv(
        files["calibrated_constrained_parameters.csv"], index_col=0
    ).loc[member_ids]
    for specie, filename in PRESCRIBED_FORCING_FILES.items():
        forcing = pd.read_csv(files[filename], index_col=0).squeeze("columns")
        values = forcing.loc[f.timebounds].to_numpy()
        scale = parameters[f"forcing_scale[{specie}]"].to_numpy()
        fill(f.forcing, values[:, None, None] * scale[None, None, :], specie=specie)

    f.run(progress=False)

    return f


def get_outputs(f: fair.FAIR, member_ids: list[int]) -> pd.DataFrame:
    """Get our output variables from the run (one row per variable and member)"""
    # The value for year y is the state at timebound y (1 January)
    years = f.timebounds[:-1]

    def per_member(values) -> pd.DataFrame:  # type: ignore[no-untyped-def]
        values = values.sel(scenario=SCENARIO, timebounds=years)
        return pd.DataFrame(
            values.transpose("config", "timebounds").to_numpy(),
            index=pd.Index([str(m) for m in member_ids], name="ensemble_member"),
            columns=years.astype(int),
        )

    outputs = {
        ("Surface Air Temperature Change", "K"): per_member(f.temperature.sel(layer=0)),
        ("Effective Radiative Forcing", "W/m^2"): per_member(f.forcing_sum),
        ("Effective Radiative Forcing|Anthropogenic", "W/m^2"): per_member(
            f.forcing_sum
            - f.forcing.sel(specie="Solar")
            - f.forcing.sel(specie="Volcanic")
        ),
        ("Heat Uptake", "W/m^2"): per_member(f.toa_imbalance),
    }
    for variable, (unit, species) in FORCING_OUTPUTS.items():
        outputs[(variable, unit)] = per_member(
            f.forcing.sel(specie=list(species)).sum("specie")
        )
    for variable, (unit, specie) in CONCENTRATION_OUTPUTS.items():
        outputs[(variable, unit)] = per_member(f.concentration.sel(specie=specie))

    return pd.concat(outputs, names=["variable", "unit"])


def round_significant(df: pd.DataFrame) -> pd.DataFrame:
    """Round to `SIGNIFICANT_FIGURES` significant figures"""
    return df.apply(
        lambda col: col.map(lambda v: float(f"{v:.{SIGNIFICANT_FIGURES}g}"))
    )


def main() -> None:
    """Generate the data"""
    files = get_calibration_files()
    inputs = load_inputs()
    (model,) = inputs.index.get_level_values("model").unique()
    (scenario,) = inputs.index.get_level_values("scenario").unique()
    (region,) = inputs.index.get_level_values("region").unique()

    # The calibration's members, in the parameter file's order
    member_ids = (
        pd.read_csv(files["calibrated_constrained_parameters.csv"], index_col=0)
        .index[:N_MEMBERS]
        .tolist()
    )

    # The input is shared by the cases, it lives in this directory
    inputs.to_csv(HERE / "input.csv")

    for directory, stochastic in CASES.items():
        f = run_fair(inputs, files, member_ids, stochastic=stochastic)
        outputs = get_outputs(f, member_ids)

        expected = pd.concat(
            {(model, scenario, region): outputs},
            names=["model", "scenario", "region"],
        ).reorder_levels([*INDEX_COLUMNS, "ensemble_member"])

        out_dir = HERE.parent / directory
        out_dir.mkdir(exist_ok=True)
        round_significant(expected.loc[:, OUTPUT_YEARS]).to_csv(
            out_dir / "expected-output.csv"
        )


if __name__ == "__main__":
    main()
