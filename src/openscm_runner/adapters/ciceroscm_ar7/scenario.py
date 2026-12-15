"""Scientific policy and preparation for CICERO-SCM AR7 scenarios."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from math import isfinite
from numbers import Integral
from pathlib import Path
from types import MappingProxyType
from typing import Literal

import pandas as pd

from .emissions import read_gaspam, translate_emissions
from .land_use_forcing import IRRIGATION_ERF, LAND_USE_ALBEDO_ERF, AFOLULandUseForcing
from .natural_forcing import read_natural_forcing
from .resources import CiceroResources

_ZERO_IF_MISSING = frozenset({"BMB_AEROS_BC", "BMB_AEROS_OC", "HCFC-123"})
_ZERO_ALWAYS = frozenset({"H-1202"})
_ZERO_CONCENTRATIONS_IF_MISSING = frozenset({"H-1202", "HCFC-123"})


@dataclass(frozen=True)
class CiceroScenarioPolicy:
    """
    Explicit interpretation of CICERO AR7 scenario resources

    Boundary tolerances are absolute and relative pairs in native emission
    units. Natural-emission files must use the selected gas table's native
    units; their first row is labelled by `natural_emissions_start_year`.
    History and concentration selectors use the source CSV headers.
    """

    history_selection: Mapping[str, str]
    """Selectors for the historical emissions resource"""

    concentration_selection: Mapping[str, str]
    """Selectors for the historical concentrations resource"""

    boundary_tolerances: Mapping[str, tuple[float, float]]
    """Absolute and relative overlap tolerances by native component"""

    boundary_owner: Literal["history", "scenario"]
    """Which emissions source supplies the overlapping year"""

    emissions_start_year: int
    """First year of emissions-driven model operation"""

    natural_emissions_start_year: int
    """Year corresponding to the first natural-emissions row"""

    land_use_albedo_erf: float = LAND_USE_ALBEDO_ERF
    """Land-use albedo ERF in W/m^2 at the historical reference year"""

    irrigation_erf: float = IRRIGATION_ERF
    """Irrigation ERF in W/m^2 at the historical reference year"""

    def __post_init__(self) -> None:
        """Validate settings and freeze the selectors and tolerances"""
        for name in ("history_selection", "concentration_selection"):
            selection = dict(getattr(self, name))
            if not selection or any(
                not isinstance(key, str)
                or not key
                or not isinstance(value, str)
                or not value
                for key, value in selection.items()
            ):
                msg = f"{name} must contain explicit string selectors"
                raise ValueError(msg)
            object.__setattr__(self, name, MappingProxyType(selection))
        tolerances = dict(self.boundary_tolerances)
        for component, pair in tolerances.items():
            if not isinstance(component, str) or not component or len(pair) != 2:
                msg = "Invalid boundary tolerance component or pair"
                raise ValueError(msg)
            if any(
                isinstance(value, bool) or not isfinite(value) or value < 0
                for value in pair
            ):
                msg = "Boundary tolerances must be finite and non-negative"
                raise ValueError(msg)
            tolerances[component] = (float(pair[0]), float(pair[1]))
        object.__setattr__(self, "boundary_tolerances", MappingProxyType(tolerances))
        if self.boundary_owner not in ("history", "scenario"):
            msg = "boundary_owner must be 'history' or 'scenario'"
            raise ValueError(msg)
        for name in ("emissions_start_year", "natural_emissions_start_year"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, Integral):
                msg = f"{name} must be an integer"
                raise TypeError(msg)
        if not 1750 < self.emissions_start_year <= 2023:
            msg = "emissions_start_year must be in 1751-2023"
            raise ValueError(msg)
        if self.natural_emissions_start_year > 1750:
            msg = "Natural emissions must begin by 1750"
            raise ValueError(msg)


def _selected_csv(path: str | Path, selection: Mapping[str, str]) -> pd.DataFrame:
    frame = pd.read_csv(path)
    if not frame.columns.is_unique:
        msg = f"Duplicate CSV columns in {path}"
        raise ValueError(msg)
    for column, value in selection.items():
        if column not in frame:
            msg = f"Missing selection column {column!r} in {path}"
            raise ValueError(msg)
        frame = frame.loc[frame[column] == value]
    if frame.empty:
        msg = f"No resource rows match {dict(selection)!r} in {path}"
        raise ValueError(msg)
    return frame


def _finite(frame: pd.DataFrame, description: str) -> pd.DataFrame:
    numeric = pd.DataFrame(
        {column: pd.to_numeric(frame[column], errors="raise") for column in frame},
        index=frame.index,
    ).astype(float)
    invalid = ~numeric.map(isfinite)
    if invalid.to_numpy().any():
        locations = [
            f"{column!r} at {year!r}"
            for column in numeric.columns
            for year in numeric.index[invalid[column]]
        ]
        msg = (
            f"{description} must contain finite values; "
            f"{len(locations)} invalid entries; first 10: {', '.join(locations[:10])}"
        )
        raise ValueError(msg)
    return numeric


def read_emissions_csv(
    path: str | Path,
    selection: Mapping[str, str],
    *,
    year_offset: float = 0.0,
    inventory: bool = False,
    variable_prefix: str = "",
    variable_mapping: Mapping[str, str] | None = None,
    exclude_gross_co2: bool = False,
) -> pd.DataFrame:
    """
    Read resource emissions with explicit annual sample interpretation

    A 0.5 offset maps mid-year samples to integration years without interpolation.
    Inventory source-model labels are per-species provenance and are not kept
    as scenario metadata. Inventory loading excludes aggregate and gross CO2
    diagnostics; `exclude_gross_co2` excludes only gross diagnostics without
    discarding other metadata.

    Parameters
    ----------
    path
        CSV resource to read

    selection
        Exact CSV-column selectors

    year_offset
        Offset subtracted from each source year

    inventory
        Whether to retain only variable, unit and region as metadata

    variable_prefix
        Prefix to add after applying any variable mapping

    variable_mapping
        Explicit source-to-output variable names

    exclude_gross_co2
        Whether to remove gross-positive and gross-removal diagnostics

    Returns
    -------
    :
        Wide dataframe with lowercase metadata names and integer annual columns
    """
    raw = _selected_csv(path, selection)
    if (
        inventory
        or exclude_gross_co2
        or variable_prefix
        or variable_mapping is not None
    ):
        variable_columns = [
            column
            for column in raw.columns
            if isinstance(column, str) and column.lower() == "variable"
        ]
        if len(variable_columns) != 1:
            msg = "Emissions CSV must have exactly one variable column"
            raise ValueError(msg)
        column = variable_columns[0]
        variables = raw[column]
        if not variables.map(
            lambda value: isinstance(value, str) and bool(value)
        ).all():
            msg = "Emissions CSV variables must be non-empty strings"
            raise ValueError(msg)
        if inventory or exclude_gross_co2:
            diagnostics = {
                "Emissions|CO2|Gross Positive Emissions",
                "Emissions|CO2|Gross Removals",
            }
            if inventory:
                diagnostics.add("Emissions|CO2")
            raw = raw.loc[~variables.isin(diagnostics)].copy()
            variables = raw[column]
        if variable_prefix and variables.str.startswith(variable_prefix).any():
            msg = "Bare-variable resource contains already prefixed variables"
            raise ValueError(msg)
        raw = raw.copy()
        if variable_mapping is not None:
            variables = variables.replace(dict(variable_mapping))
        raw[column] = variable_prefix + variables
    metadata: list[str] = []
    year_columns: list[str] = []
    years: list[int] = []
    for column in raw.columns:
        if not isinstance(column, str):
            msg = "Emissions CSV column names must be strings"
            raise TypeError(msg)
        if column.replace(".", "", 1).isdecimal():
            annual_year = float(column) - year_offset
            if not isfinite(annual_year) or not annual_year.is_integer():
                msg = f"Emissions year {column!r} does not match offset {year_offset}"
                raise ValueError(msg)
            year_columns.append(column)
            years.append(int(annual_year))
        else:
            metadata.append(column)
    if not years or any(right != left + 1 for left, right in pairwise(years)):
        msg = "Emissions CSV years must be increasing and consecutive"
        raise ValueError(msg)
    if inventory:
        metadata = [
            column
            for column in metadata
            if column.lower() in {"variable", "unit", "region"}
        ]
    frame = raw.set_index(metadata).loc[:, year_columns].copy()
    frame.index.names = [name.lower() for name in metadata]
    frame.columns = pd.Index(years, dtype="int64")
    return frame


def read_concentrations(
    path: str | Path,
    gaspam: str | Path,
    selection: Mapping[str, str],
    years: list[int],
) -> pd.DataFrame:
    """
    Translate historical concentrations to CICERO component units

    Only absent H-1202 and HCFC-123 are filled with zero. Provided values,
    including invalid ones, are never replaced by the missing-species policy.

    Parameters
    ----------
    path
        RCMIP concentrations CSV

    gaspam
        Native gas table, including concentration units

    selection
        Exact CSV-column selectors

    years
        Annual years to read

    Returns
    -------
    :
        Concentrations indexed by year, with native component columns
    """
    raw = _selected_csv(path, selection)
    required = {"Variable", "Unit", "Region"}
    if not required.issubset(raw.columns) or not (raw["Region"] == "World").all():
        msg = "Concentrations require Variable, Unit and Region='World'"
        raise ValueError(msg)
    gas = pd.read_csv(gaspam, sep=r"\s+", index_col=0)
    if not gas.index.is_unique or "CONC_UNIT" not in gas:
        msg = "gaspam requires unique components and CONC_UNIT"
        raise ValueError(msg)
    units = gas.loc[gas["CONC_UNIT"].isin(["ppm", "ppb", "ppt"]), "CONC_UNIT"]
    aliases = {
        "CFC11": "CFC-11",
        "CFC12": "CFC-12",
        "CFC113": "CFC-113",
        "CFC114": "CFC-114",
        "CFC115": "CFC-115",
        "HCFC22": "HCFC-22",
        "HCFC141b": "HCFC-141b",
        "HCFC142b": "HCFC-142b",
        "HCFC123": "HCFC-123",
        "Halon1202": "H-1202",
        "Halon1211": "H-1211",
        "Halon1301": "H-1301",
        "Halon2402": "H-2402",
    }
    if not set(map(str, years)).issubset(raw.columns):
        msg = f"Concentrations must cover {years[0]}-{years[-1]}"
        raise ValueError(msg)
    converted: dict[str, list[float]] = {}
    scales = {"ppm": 1e-6, "ppb": 1e-9, "ppt": 1e-12}
    for _, row in raw.iterrows():
        variable = row["Variable"]
        if not isinstance(variable, str) or not variable.startswith(
            "Atmospheric Concentrations|"
        ):
            msg = f"Invalid concentration variable {variable!r}"
            raise ValueError(msg)
        suffix = variable.split("|")[-1]
        component = aliases.get(suffix, suffix)
        if component not in units:
            continue
        if component in converted:
            msg = f"Duplicate concentrations for {component}"
            raise ValueError(msg)
        unit = row["Unit"]
        if unit not in scales:
            msg = f"Unsupported concentration unit {unit!r}"
            raise ValueError(msg)
        factor = scales[unit] / scales[units[component]]
        values = pd.to_numeric(row[[str(year) for year in years]], errors="raise")
        converted[component] = [float(value) * factor for value in values]
    optional = set(units.index) & _ZERO_CONCENTRATIONS_IF_MISSING
    for component in sorted(optional - set(converted)):
        converted[component] = [0.0] * len(years)
    missing = set(units.index) - set(converted)
    if missing:
        msg = f"Missing required concentrations: {sorted(missing)}"
        raise ValueError(msg)
    return _finite(
        pd.DataFrame(converted, index=pd.Index(years, name="year")),
        "Concentrations",
    )


def _history(resources: CiceroResources, policy: CiceroScenarioPolicy) -> pd.DataFrame:
    frame = read_emissions_csv(
        resources.historical_emissions, policy.history_selection, inventory=True
    )
    years = list(range(1750, 2024))
    if frame.columns[0] != 1750 or not set(years).issubset(frame.columns):
        msg = "Historical emissions must cover 1750-2023 beginning in 1750"
        raise ValueError(msg)
    return translate_emissions(frame.loc[:, years], resources.gaspam)


def _natural(path: str | Path, component: str, origin: int, end: int) -> pd.DataFrame:
    raw = pd.read_csv(path, header=None, skip_blank_lines=False)
    if raw.shape[1] != 1:
        msg = f"Natural {component} must be a single column"
        raise ValueError(msg)
    raw.columns = pd.Index([component])
    raw.index = pd.Index(range(origin, origin + len(raw)), name="year")
    if end not in raw.index:
        msg = f"Natural {component} does not cover 1750-{end}"
        raise ValueError(msg)
    return _finite(raw.loc[1750:end], f"Natural {component}")


def prepare_scenario(
    emissions: pd.DataFrame,
    resources: CiceroResources,
    policy: CiceroScenarioPolicy,
    *,
    scenname: str,
) -> dict[str, object]:
    """
    Prepare CICERO AR7 inputs from one scenario and explicit resources

    Land-use forcing uses historical AFOLU through 2023 even if the scenario
    owns that year in the emissions supplied to the model. However, a 
    matching check is applied to ensure that emissions align here.
    Note also that decisions on what exactly the AR7 scenarios are
    defined to be is not fully settled yet, see decision B23.

    Parameters
    ----------
    emissions
        Annual emissions for one AR7 scenario

    resources
        Explicit CICERO input resources

    policy
        Resource selectors, boundary settings and forcing parameters

    scenname
        Native scenario identifier

    Returns
    -------
    :
        Native scenario inputs for CICERO's distribution runner
    """
    scenario = translate_emissions(emissions, resources.gaspam)
    if scenario.index[0] != 2023:
        msg = "AR7 scenario emissions must start with the 2023 boundary"
        raise ValueError(msg)
    history = _history(resources, policy)
    required = set(read_gaspam(resources.gaspam))
    for frame in (history, scenario):
        for component in sorted(required & _ZERO_ALWAYS):
            frame[component] = 0.0
        for component in sorted((required & _ZERO_IF_MISSING) - set(frame.columns)):
            frame[component] = 0.0
    if set(scenario.columns) != set(history.columns):
        msg = "Scenario and history must contain the same complete species"
        raise ValueError(msg)
    if set(history.columns) != required:
        msg = (
            "Emissions must cover all gaspam components; missing "
            f"{sorted(required - set(history.columns))}"
        )
        raise ValueError(msg)
    if set(policy.boundary_tolerances) != required:
        msg = "Explicit boundary tolerances are required for every component"
        raise ValueError(msg)
    scenario = scenario.loc[:, history.columns]
    for component in required:
        historical_value = float(history[component].to_numpy(dtype=float)[-1])
        scenario_value = float(scenario[component].to_numpy(dtype=float)[0])
        absolute, relative = policy.boundary_tolerances[component]
        if abs(scenario_value - historical_value) > (
            absolute + relative * abs(historical_value)
        ):
            msg = f"Historical boundary mismatch for {component} in 2023"
            raise ValueError(msg)
    if policy.boundary_owner == "history":
        combined = pd.concat([history, scenario.loc[2024:]])
    else:
        combined = pd.concat([history.loc[:2022], scenario])
    combined = _finite(combined, "Translated emissions")
    helper = AFOLULandUseForcing.from_history(
        history["CO2_lu"],
        land_use_albedo_erf=policy.land_use_albedo_erf,
        irrigation_erf=policy.irrigation_erf,
    )
    land_use_emissions = pd.concat([history["CO2_lu"], scenario["CO2_lu"].loc[2024:]])
    land_use = helper.calculate(land_use_emissions)
    end = int(scenario.index[-1])
    forcing = read_natural_forcing(
        resources.natural_forcing, list(range(1750, end + 1))
    )
    concentrations = read_concentrations(
        resources.historical_concentrations,
        resources.gaspam,
        policy.concentration_selection,
        list(range(1750, 2024)),
    )
    return {
        "scenname": scenname,
        "nystart": 1750,
        "nyend": end,
        "emstart": policy.emissions_start_year,
        "conc_run": False,
        "sunvolc": 1,
        "idtm": 24,
        "gaspam_file": str(resources.gaspam),
        "emissions_data": combined.rename(
            columns={"CO2": "CO2_FF", "CO2_lu": "CO2_AFOLU"}
        ),
        "concentrations_data": concentrations,
        "nat_ch4_data": _natural(
            resources.natural_ch4, "CH4", policy.natural_emissions_start_year, end
        ),
        "nat_n2o_data": _natural(
            resources.natural_n2o, "N2O", policy.natural_emissions_start_year, end
        ),
        "rf_sun_data": forcing["Solar"].to_numpy(),
        "rf_volc_data": forcing[["Volcanic"]].to_numpy(),
        "rf_luc_data": land_use.to_numpy(),
    }