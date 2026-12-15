"""Translate OpenSCM emissions to CICERO-native inputs."""

from __future__ import annotations

import csv
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise
from math import isfinite
from numbers import Integral
from pathlib import Path

import pandas as pd

from openscm_runner.optional_dependencies import import_optional_dependency


_OPENSCM_VARIABLES: Mapping[str, str] = {
    "CO2": "CO2|Energy and Industrial Processes",
    "CO2_lu": "CO2|AFOLU",
    "CFC-113": "CFC113",
    "CFC-114": "CFC114",
    "SO2": "Sulfur",
    "NMVOC": "VOC",
    "CFC-11": "CFC11",
    "CFC-115": "CFC115",
    "CFC-12": "CFC12",
    "HCFC-141b": "HCFC141b",
    "HCFC-142b": "HCFC142b",
    "HCFC-22": "HCFC22",
    "H-1211": "Halon1211",
    "H-1301": "Halon1301",
    "H-2402": "Halon2402",
    "CH4": "CH4",
    "N2O": "N2O",
    "CH3Br": "CH3Br",
    "CCl4": "CCl4",
    "CH3CCl3": "CH3CCl3",
    "HCFC-123": "HCFC-123",
    "HFC125": "HFC125",
    "HFC134a": "HFC134a",
    "HFC143a": "HFC143a",
    "HFC227ea": "HFC227ea",
    "HFC23": "HFC23",
    "HFC245fa": "HFC245fa",
    "HFC32": "HFC32",
    "HFC4310mee": "HFC4310mee",
    "C2F6": "C2F6",
    "C6F14": "C6F14",
    "CF4": "CF4",
    "SF6": "SF6",
    "NOx": "NOx",
    "CO": "CO",
    "NH3": "NH3",
    "BMB_AEROS_BC": "BMB_AEROS_BC",
    "BMB_AEROS_OC": "BMB_AEROS_OC",
    "BC": "BC",
    "OC": "OC",
    "H-1202": "Halon1202",
    "C3F8": "C3F8",
    "C4F10": "C4F10",
    "C5F12": "C5F12",
    "C7F16": "C7F16",
    "C8F18": "C8F18",
    "cC4F8": "cC4F8",
    "SO2F2": "SO2F2",
    "HFC236fa": "HFC236fa",
    "HFC152a": "HFC152a",
    "HFC365mfc": "HFC365mfc",
    "CH2Cl2": "CH2Cl2",
    "CHCl3": "CHCl3",
    "CH3Cl": "CH3Cl",
    "NF3": "NF3",
}


def _normalise_emissions_variable(variable: str) -> str:
    prefix, separator, species = variable.rpartition("|")
    species = species.replace("-", "")
    if species == "HFC4310":
        species = "HFC4310mee"
    return prefix + separator + species


_VARIABLE_TO_COMPONENT = {
    _normalise_emissions_variable(f"Emissions|{variable}"): component
    for component, variable in _OPENSCM_VARIABLES.items()
}
_VARIABLE_TO_COMPONENT.update(
    {
        "Emissions|CO2|Fossil": "CO2",
        "Emissions|CO2|Biosphere": "CO2_lu",
        "Emissions|NMVOC": "NMVOC",
        "Emissions|SOx": "SO2",
    }
)

for _component, _variable in _OPENSCM_VARIABLES.items():
    _family = (
        "HFC"
        if _component.startswith("HFC")
        else "PFC"
        if _component
        in {
            "CF4",
            "C2F6",
            "C3F8",
            "C4F10",
            "C5F12",
            "C6F14",
            "C7F16",
            "C8F18",
            "cC4F8",
        }
        else None
    )
    if _family is not None:
        for _group in (_family, "F-gases", f"F-gases|{_family}"):
            _VARIABLE_TO_COMPONENT[
                _normalise_emissions_variable(f"Emissions|{_group}|{_variable}")
            ] = _component
    elif _component in {"SF6", "NF3", "SO2F2"}:
        _VARIABLE_TO_COMPONENT[f"Emissions|F-gases|{_variable}"] = _component


@dataclass(frozen=True, slots=True)
class GasSpec:
    """A CICERO component and native emission unit from a gas-table row"""

    component: str
    """Native gas component"""

    emission_unit: str
    """Native emission unit token"""


def read_gaspam(path: str | Path) -> dict[str, GasSpec]:
    """
    Read CICERO emission components and units from a tab-separated gas table

    Parameters
    ----------
    path
        Path to the native gas table

    Returns
    -------
    :
        Specifications keyed by native component, including land-use CO2
    """
    with Path(path).open(encoding="ascii", newline="") as file:
        reader = csv.DictReader(file, delimiter="\t")
        required = {"GAS", "EM_UNIT"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            msg = "gaspam must contain GAS and EM_UNIT columns"
            raise ValueError(msg)

        gases: dict[str, GasSpec] = {}
        for row in reader:
            component = row["GAS"]
            unit = row["EM_UNIT"]
            if not component or not unit or unit == "X":
                continue
            if component in gases:
                msg = f"Duplicate gaspam component {component!r}"
                raise ValueError(msg)
            gases[component] = GasSpec(component, unit)

    co2 = gases.get("CO2")
    if co2 is None:
        msg = "gaspam is missing the required CO2 component"
        raise ValueError(msg)
    gases["CO2_lu"] = GasSpec("CO2_lu", co2.emission_unit)
    return gases


def cicero_emissions_unit(spec: GasSpec) -> str:
    """
    Convert a native emission unit token to an annual OpenSCM-units unit

    Parameters
    ----------
    spec
        CICERO component and native emission unit

    Returns
    -------
    :
        Annual emissions unit, including its species or mass basis
    """
    raw = spec.emission_unit
    if spec.component == "N2O" and raw == "Tg_N":
        return "TgN2ON / yr"
    if "_" in raw:
        return f"{raw.replace('_', '')} / yr"
    component = {
        "H-1202": "Halon1202",
        "H-1211": "Halon1211",
        "H-1301": "Halon1301",
        "H-2402": "Halon2402",
    }.get(spec.component, spec.component)
    component = component.replace("-", "").replace("BMB_AEROS_", "")
    return f"{raw}{component} / yr"


def translate_emissions(emissions: pd.DataFrame, gaspam_path: str | Path) -> pd.DataFrame:
    """
    Convert one OpenSCM emissions frame to CICERO component columns

    Input uses annual integer year columns and variable, unit and region index
    levels. Only World emissions are supported. Unprovided species are omitted
    for the caller to handle through its explicit history and splice policy.

    Parameters
    ----------
    emissions
        Wide annual emissions dataframe for one scenario

    gaspam_path
        Path to the native gas table

    Returns
    -------
    :
        Annual emissions indexed by year, with native component columns
    """
    if not isinstance(emissions, pd.DataFrame):
        msg = "emissions must be a pandas DataFrame"
        raise TypeError(msg)
    names: list[str] = []
    for name in emissions.index.names:
        if not isinstance(name, str) or not name:
            msg = "emissions index level names must be non-empty strings"
            raise TypeError(msg)
        names.append(name)
    if len(names) != len(set(names)):
        msg = "emissions index level names must be unique"
        raise ValueError(msg)
    required = {"variable", "unit", "region"}
    missing = required - set(names)
    if missing:
        msg = f"emissions index is missing levels {sorted(missing)}"
        raise ValueError(msg)
    if emissions.empty or emissions.shape[1] == 0:
        msg = "emissions must contain at least one series and year"
        raise ValueError(msg)

    years: list[int] = []
    for year in emissions.columns:
        if isinstance(year, bool) or not isinstance(year, Integral):
            msg = "emissions year columns must be integers"
            raise TypeError(msg)
        years.append(int(year))
    if any(right != left + 1 for left, right in pairwise(years)):
        msg = "emissions years must be unique, increasing and consecutive"
        raise ValueError(msg)

    for name in set(names) - required:
        if emissions.index.get_level_values(name).nunique(dropna=False) != 1:
            msg = f"metadata level {name!r} must be constant per input"
            raise ValueError(msg)
    regions = emissions.index.get_level_values("region")
    if not (regions == "World").all():
        msg = "CICERO emissions input currently supports region='World'"
        raise ValueError(msg)

    gases = read_gaspam(gaspam_path)
    translated: dict[str, list[float]] = {}
    for position, key in enumerate(emissions.index):
        variable = key[names.index("variable")]
        unit = key[names.index("unit")]
        if not isinstance(variable, str):
            msg = "Emissions variables must be strings"
            raise TypeError(msg)
        try:
            component = _VARIABLE_TO_COMPONENT[_normalise_emissions_variable(variable)]
        except KeyError as exc:
            msg = f"Unsupported CICERO emissions variable {variable!r}"
            raise ValueError(msg) from exc
        if component not in gases:
            msg = f"Variable {variable!r} maps to {component!r}, absent from gaspam"
            raise ValueError(msg)
        if component in translated:
            msg = f"Duplicate emissions series for {component!r}"
            raise ValueError(msg)
        if not isinstance(unit, str) or not unit:
            msg = f"Emissions unit for {variable!r} must be a string"
            raise TypeError(msg)

        values = pd.to_numeric(emissions.iloc[position], errors="raise").to_numpy(
            dtype=float
        )
        if not all(isfinite(value) for value in values):
            msg = f"Emissions for {variable!r} must be finite"
            raise ValueError(msg)
        factor = _unit_conversion_factor(
            unit, cicero_emissions_unit(gases[component]), component
        )
        translated[component] = [value * factor for value in values]

    return pd.DataFrame(translated, index=pd.Index(years, name="year"), dtype=float)


def _unit_conversion_factor(source: str, target: str, component: str) -> float:
    units = import_optional_dependency(
        "openscm_units",
        requirement="openscm-units",
        callable_name="translate_emissions",
        extra="ciceroscm",
    )
    errors = import_optional_dependency(
        "pint.errors",
        requirement="pint",
        callable_name="translate_emissions",
        extra="ciceroscm",
    )
    registry = units.unit_registry
    contexts = {"NOx": "NOx_conversions", "NH3": "NH3_conversions"}
    context = contexts.get(component)
    try:
        if context is None:
            factor = float((1.0 * registry(source)).to(target).magnitude)
        else:
            with registry.context(context):
                factor = float((1.0 * registry(source)).to(target).magnitude)
    except (errors.DimensionalityError, errors.UndefinedUnitError) as exc:
        msg = f"Cannot convert {component} emissions unit {source!r} to {target!r}"
        raise ValueError(msg) from exc
    if not isfinite(factor):
        msg = f"Non-finite unit conversion for {component!r}"
        raise ValueError(msg)
    return factor