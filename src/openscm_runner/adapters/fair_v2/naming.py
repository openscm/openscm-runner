"""
Translating between our names (and units) and FaIR's

The mapping from our gas names to FaIR's species names is written out here.
The units FaIR needs are read from FaIR itself
(`fair.structure.units.desired_emissions_units`),
and emissions are converted to them with openscm-units (via pandas-openscm)
before they reach FaIR.
FaIR's own conversion doesn't check dimensions,
so a wrong unit would be converted silently.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import pandas as pd

from openscm_runner.adapters.magicc_ar6.naming import get_unique_variable_timeseries
from openscm_runner.optional_dependencies import import_optional_dependency

GAS_TO_FAIR2: dict[str, str] = {
    "BC": "BC",
    "C2F6": "C2F6",
    "C3F8": "C3F8",
    "C4F10": "C4F10",
    "C5F12": "C5F12",
    "C6F14": "C6F14",
    "C7F16": "C7F16",
    "C8F18": "C8F18",
    "CCl4": "CCl4",
    "CF4": "CF4",
    "CFC11": "CFC-11",
    "CFC113": "CFC-113",
    "CFC114": "CFC-114",
    "CFC115": "CFC-115",
    "CFC12": "CFC-12",
    "CH2Cl2": "CH2Cl2",
    "CH3Br": "CH3Br",
    "CH3CCl3": "CH3CCl3",
    "CH3Cl": "CH3Cl",
    "CH4": "CH4",
    "CHCl3": "CHCl3",
    "CO": "CO",
    "CO2|Biosphere": "CO2 AFOLU",
    "CO2|Fossil": "CO2 FFI",
    "HCFC141b": "HCFC-141b",
    "HCFC142b": "HCFC-142b",
    "HCFC22": "HCFC-22",
    "HFC125": "HFC-125",
    "HFC134a": "HFC-134a",
    "HFC143a": "HFC-143a",
    "HFC152a": "HFC-152a",
    "HFC227ea": "HFC-227ea",
    "HFC23": "HFC-23",
    "HFC236fa": "HFC-236fa",
    "HFC245fa": "HFC-245fa",
    "HFC32": "HFC-32",
    "HFC365mfc": "HFC-365mfc",
    "HFC4310mee": "HFC-4310mee",
    "Halon1211": "Halon-1211",
    "Halon1301": "Halon-1301",
    "Halon2402": "Halon-2402",
    "N2O": "N2O",
    "NF3": "NF3",
    "NH3": "NH3",
    "NMVOC": "VOC",
    "NOx": "NOx",
    "OC": "OC",
    "SF6": "SF6",
    "SO2F2": "SO2F2",
    "SOx": "Sulfur",
    "cC4F8": "c-C4F8",
}
"""
Our gas name (the variable without `"Emissions|"`) to FaIR's species name

These are the emissions of the AR7 scenarios.
FaIR's `"Halon-1202"` is left out, because it isn't one of them.
"""


def convert_units(
    timeseries: pd.DataFrame,
    desired_units: Iterable[str],
    *,
    callable_name: str,
) -> pd.DataFrame:
    """
    Convert units with openscm-units

    Parameters
    ----------
    timeseries
        Timeseries to convert, with a `unit` index level

    desired_units
        Unit to convert each row of `timeseries` to (in order)

    callable_name
        Name of the callable doing the conversion (used in error messages)

    Returns
    -------
    :
        `timeseries` in `desired_units`

    Raises
    ------
    pint.DimensionalityError
        A unit can't be converted to the desired unit
    """
    openscm_units = import_optional_dependency(
        "openscm_units",
        requirement="openscm-units",
        callable_name=callable_name,
        extra="fair-v2",
    )
    unit_conversion = import_optional_dependency(
        "pandas_openscm.unit_conversion",
        requirement="pandas-openscm",
        callable_name=callable_name,
        extra="fair-v2",
    )
    ur = openscm_units.unit_registry

    desired = pd.Series(list(desired_units), index=timeseries.index.droplevel("unit"))
    res: pd.DataFrame = unit_conversion.convert_unit(timeseries, desired, ur=ur)

    return res


def _raise_if_unknown(
    variables: Iterable[str], known: Iterable[str], description: str
) -> None:
    unknown = sorted(set(variables) - set(known))
    if unknown:
        msg = (
            f"These {description} variables aren't supported for FaIR: {unknown}. "
            f"Supported: {sorted(known)}"
        )
        raise ValueError(msg)


# ---------------------------------------------------------------------------
# Emissions
# ---------------------------------------------------------------------------


def to_fair_emissions(emissions: pd.DataFrame) -> pd.DataFrame:
    """
    Convert emissions to FaIR's names and units

    Parameters
    ----------
    emissions
        Emissions with `variable` and `unit` index levels
        (all other levels are dropped), years as columns.
        Variables are e.g. `"Emissions|CO2|Fossil"`, `"Emissions|HFC4310mee"`.

    Returns
    -------
    :
        Emissions with `variable` (FaIR's species name)
        and `unit` (the unit FaIR needs for it) index levels, years as columns

    Raises
    ------
    ValueError
        A variable isn't one FaIR can be given or appears more than once

    pint.DimensionalityError
        A unit can't be converted to the unit FaIR needs
    """
    units = import_optional_dependency(
        "fair.structure.units",
        requirement="fair",
        callable_name="to_fair_emissions",
        extra="fair-v2",
    )

    timeseries = get_unique_variable_timeseries(emissions, description="emissions")
    variables = timeseries.index.get_level_values("variable")
    _raise_if_unknown(
        variables,
        [f"Emissions|{g}" for g in GAS_TO_FAIR2.keys()],
        description="emissions",
    )

    gases = [GAS_TO_FAIR2[v.removeprefix("Emissions|")] for v in variables]
    desired = [units.desired_emissions_units[g] for g in gases]
    out = convert_units(timeseries, desired, callable_name="to_fair_emissions")
    out.index = pd.MultiIndex.from_arrays([gases, desired], names=["variable", "unit"])

    return out


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FaIROutput:
    """How to get one of our output variables from a FaIR run"""

    attribute: str
    """
    Attribute of the `fair.FAIR` object holding the values

    E.g. `"temperature"` (only the surface layer is used), `"forcing"`,
    `"forcing_sum"`, `"concentration"`, `"toa_imbalance"`.
    """
    unit: str
    """
    Unit of the output

    FaIR's arrays carry no unit metadata, so this is the only place the unit comes from.
    Concentrations are in FaIR's `desired_concentration_units`.
    """
    types: tuple[str, ...] = ()
    """
    FaIR species types to select (as in the calibration's species configs)

    All species of these types are selected and summed.
    Empty for attributes that have no species dimension
    (`"temperature"`, `"forcing_sum"`, `"toa_imbalance"`).
    Each concentration output's type is one species (e.g. `"co2"` is `"CO2"`).
    """


OUTPUT_VARIABLES: dict[str, FaIROutput] = {
    "Surface Air Temperature Change": FaIROutput(attribute="temperature", unit="K"),
    "Effective Radiative Forcing": FaIROutput(attribute="forcing_sum", unit="W/m^2"),
    "Effective Radiative Forcing|Anthropogenic": FaIROutput(
        attribute="forcing",
        unit="W/m^2",
        types=(
            "co2",
            "ch4",
            "n2o",
            "cfc-11",
            "other halogen",
            "f-gas",
            "ari",
            "aci",
            "ozone",
            "lapsi",
            "h2o stratospheric",
            "land use",
        ),
    ),
    "Effective Radiative Forcing|Greenhouse Gases": FaIROutput(
        attribute="forcing",
        unit="W/m^2",
        types=("co2", "ch4", "n2o", "cfc-11", "other halogen", "f-gas"),
    ),
    "Effective Radiative Forcing|Anthropogenic|CO2": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("co2",)
    ),
    "Effective Radiative Forcing|Anthropogenic|CH4": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("ch4",)
    ),
    "Effective Radiative Forcing|Anthropogenic|N2O": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("n2o",)
    ),
    "Effective Radiative Forcing|Anthropogenic|F-Gases": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("f-gas",)
    ),
    "Effective Radiative Forcing|Anthropogenic|Land-use Change": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("land use",)
    ),
    "Effective Radiative Forcing|Anthropogenic|Ozone": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("ozone",)
    ),
    "Effective Radiative Forcing|Anthropogenic|Aerosol": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("ari", "aci")
    ),
    "Effective Radiative Forcing|Solar": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("solar",)
    ),
    "Effective Radiative Forcing|Volcanic": FaIROutput(
        attribute="forcing", unit="W/m^2", types=("volcanic",)
    ),
    "Atmospheric Concentrations|CO2": FaIROutput(
        attribute="concentration", unit="ppm", types=("co2",)
    ),
    "Atmospheric Concentrations|CH4": FaIROutput(
        attribute="concentration", unit="ppb", types=("ch4",)
    ),
    "Atmospheric Concentrations|N2O": FaIROutput(
        attribute="concentration", unit="ppb", types=("n2o",)
    ),
    "Heat Uptake": FaIROutput(attribute="toa_imbalance", unit="W/m^2"),
}
"""
Output variables we know how to get from FaIR, and how to get each one

Names follow [STANDARD_OUTPUT_VARIABLES][openscm_runner.output_specs.] where it has one.
Units are set here, because FaIR's output carries no unit metadata
(see [FaIROutput][(m).]).
"""


def get_output_variables(
    requested: Iterable[str], supported: Iterable[str]
) -> dict[str, FaIROutput]:
    """
    Get the [FaIROutput][(m).] for each requested output variable

    Parameters
    ----------
    requested
        Our names for the requested outputs

    supported
        Our names for the outputs this adapter supports

    Returns
    -------
    :
        Our name to [FaIROutput][(m).] for each requested output

    Raises
    ------
    ValueError
        A requested output isn't supported
    """
    requested = tuple(requested)
    supported = tuple(supported)
    unsupported = [v for v in requested if v not in supported]
    if unsupported:
        msg = (
            f"Output variables {unsupported!r} aren't supported by this adapter. "
            f"Supported: {list(supported)!r}"
        )
        raise ValueError(msg)

    return {v: OUTPUT_VARIABLES[v] for v in requested}


def _to_annual(values: pd.DataFrame) -> pd.DataFrame:
    """
    Convert FaIR's timebound values to annual values

    FaIR reports states (temperature, forcing, concentrations etc.)
    on timebounds, i.e. the instant at the start of each year,
    and has one more timebound than years.
    Year y is the value at timebound y (the start of year y),
    as in fair-calibrate and the NGFS FaIR runs.
    The last timebound (the end of the last year) is dropped,
    so there is one value per year of emissions.

    Parameters
    ----------
    values
        Values with timebounds as columns

    Returns
    -------
    :
        Values with integer years as columns

    Raises
    ------
    ValueError
        A timebound isn't a whole year
    """
    timebounds = values.columns[:-1].to_numpy(dtype=float)
    if (timebounds % 1 != 0).any():
        msg = f"Expected whole-year timebounds, received {values.columns.tolist()}"
        raise ValueError(msg)

    out = values.iloc[:, :-1]
    out.columns = timebounds.astype(int)

    return out


def from_fair_output(  # noqa: PLR0913
    raw: Any,
    *,
    scenario: str,
    output_variables: Mapping[str, FaIROutput],
    species_types: Mapping[str, str],
    first_year: int,
    last_year: int,
    experiment_levels: Mapping[str, Any],
) -> pd.DataFrame:
    """
    Convert FaIR's output to our names

    Parameters
    ----------
    raw
        `fair.FAIR` object after `run`
        (it may hold several scenarios, i.e. several experiments)

    scenario
        FaIR's name for the scenario (experiment) to convert
        (one of the names given to `define_scenarios`)

    output_variables
        Our name to [FaIROutput][(m).] for each output

    species_types
        FaIR specie name to its type, from the calibration's species configs

    first_year
        First year to keep

    last_year
        Last year to keep, normally the last year of the input emissions.

    experiment_levels
        Index levels (and their values) that identify the experiment.
        These are added to the output (as the first levels).

    Returns
    -------
    :
        Output with `variable`, `region`, `unit` and `config` index levels
        (plus the experiment's levels), years as columns.
        `config` is FaIR's ensemble member ID.

    Raises
    ------
    ValueError
        An output variable's types select no species in the calibration,
        or a timebound isn't a whole year
    """
    rows = []
    for variable, spec in output_variables.items():
        da = getattr(raw, spec.attribute)
        if spec.attribute == "temperature":
            da = da.sel(layer=0)
        elif spec.types:
            species = [s for s, t in species_types.items() if t in spec.types]
            if not species:
                msg = f"No FaIR species of types {spec.types} for {variable!r}"
                raise ValueError(msg)
            # skipna=False: a species FaIR couldn't compute (NaN)
            # must make the output NaN (so the member fails), not drop out
            da = da.sel(specie=species).sum("specie", skipna=False)

        values = da.sel(scenario=scenario).to_pandas().T
        values = _to_annual(values)
        values = values.loc[:, first_year:last_year]
        rows.append((variable, spec.unit, values))

    out = pd.concat(
        {(variable, "World", unit): values for variable, unit, values in rows},
        names=["variable", "region", "unit", "config"],
    )

    if experiment_levels:
        index_manipulation = import_optional_dependency(
            "pandas_openscm.index_manipulation",
            requirement="pandas-openscm",
            callable_name="from_fair_output",
            extra="fair-v2",
        )
        out = index_manipulation.set_index_levels_func(
            out, levels_to_set=dict(experiment_levels)
        )
        out = out.reorder_levels(
            [*experiment_levels, "variable", "region", "unit", "config"]
        )

    return out
