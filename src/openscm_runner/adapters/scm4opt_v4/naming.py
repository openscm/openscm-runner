"""
Translating between our names (and units) and SCM4OPT's

SCM4OPT reports its outputs with the RCMIP phase 3 variable names.
We offer each output under one name only, openscm-runner's:
the name the MAGICC AR6 adapters use (and openscm-runner's shared tests,
e.g. `Effective Radiative Forcing|CO2`).
Outputs no other adapter offers keep their RCMIP phase 3 names.
Unit conversions of the inputs are done with openscm-units.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import pandas as pd

from openscm_runner.optional_dependencies import import_optional_dependency

INPUT_TIMESERIES_LEVELS: tuple[str, ...] = ("variable", "region", "unit")
"""
Index levels that describe each timeseries in the inputs these adapters run

Every other index level identifies the experiment.
"""

ERF_OUTPUT_VARIABLES: Mapping[str, str] = {
    "Surface Air Temperature Change": "Surface Air Temperature Change",
    "Surface Ocean Temperature Change": "Surface Ocean Temperature Change",
    "Effective Radiative Forcing": "Effective Radiative Forcing",
    "Heat Uptake": "Heat Uptake",
    "Heat Uptake|Ocean": "Heat Uptake|Ocean",
    "Heat Content|Ocean": "Heat Content|Ocean",
}
"""Outputs of the ERF-driven runs: our name to SCM4OPT's (RCMIP phase 3) name"""

_ERF = "Effective Radiative Forcing"
_ANTHRO = f"{_ERF}|Anthropogenic"

COUPLED_OUTPUT_VARIABLES: Mapping[str, str] = {
    **ERF_OUTPUT_VARIABLES,
    # As the MAGICC AR6 adapters
    f"{_ERF}|Anthropogenic": _ANTHRO,
    f"{_ERF}|CO2": f"{_ANTHRO}|CO2",
    f"{_ERF}|CH4": f"{_ANTHRO}|CH4",
    f"{_ERF}|N2O": f"{_ANTHRO}|N2O",
    f"{_ERF}|F-Gases": f"{_ANTHRO}|F-Gases",
    f"{_ERF}|Montreal Protocol Halogen Gases": f"{_ANTHRO}|Montreal Gases",
    f"{_ERF}|Aerosols": f"{_ANTHRO}|Aerosol",
    f"{_ERF}|Tropospheric Ozone": f"{_ANTHRO}|Ozone|Tropospheric Contribution",
    f"{_ERF}|Stratospheric Ozone": f"{_ANTHRO}|Ozone|Stratospheric Contribution",
    f"{_ERF}|Land-use Change": f"{_ANTHRO}|Albedo Change",
    f"{_ERF}|Solar": f"{_ERF}|Natural|Solar",
    f"{_ERF}|Volcanic": f"{_ERF}|Natural|Volcanic",
    # Other SCM4OPT outputs, with their RCMIP phase 3 names
    f"{_ANTHRO}|Other|BC on Snow": f"{_ANTHRO}|Other|BC on Snow",
    f"{_ANTHRO}|Other|Contrails and Contrail-induced Cirrus": (
        f"{_ANTHRO}|Other|Contrails and Contrail-induced Cirrus"
    ),
    f"{_ERF}|Natural": f"{_ERF}|Natural",
    "Atmospheric Concentrations|CO2": "Atmospheric Concentrations|CO2",
    "Atmospheric Concentrations|CH4": "Atmospheric Concentrations|CH4",
    "Atmospheric Concentrations|N2O": "Atmospheric Concentrations|N2O",
    "Carbon Pool|Atmosphere": "Carbon Pool|Atmosphere",
    "Carbon Pool|Land": "Carbon Pool|Land",
    "Carbon Pool|Land|Vegetation": "Carbon Pool|Land|Vegetation",
    "Carbon Pool|Land|Litter": "Carbon Pool|Land|Litter",
    "Carbon Pool|Land|Soil": "Carbon Pool|Land|Soil",
    "Carbon Pool|Ocean": "Carbon Pool|Ocean",
    "Carbon Flux|Land|Net Primary Production": (
        "Carbon Flux|Land|Net Primary Production"
    ),
}
"""
Outputs of the concentration- and emission-driven runs:
our name to SCM4OPT's (RCMIP phase 3) name
"""


def to_scm4opt_names(
    requested: Iterable[str], supported: Mapping[str, str]
) -> frozenset[str]:
    """
    Get SCM4OPT's names of the requested outputs

    Parameters
    ----------
    requested
        Our names of the outputs (each one in `supported`,
        which the `run_*` functions check)

    supported
        Our name to SCM4OPT's name

    Returns
    -------
    :
        SCM4OPT's names (each one once)
    """
    return frozenset(supported[v] for v in requested)


def from_scm4opt_output(
    data: pd.DataFrame,
    *,
    requested: Iterable[str],
    supported: Mapping[str, str],
    experiment_levels: Mapping[str, object],
) -> pd.DataFrame:
    """
    Convert SCM4OPT's output to our names

    Parameters
    ----------
    data
        Output of one ensemble member
        (`variable`, `region` and `unit` index levels, years as columns)

    requested
        Our names of the outputs to return (in this order)

    supported
        Our name to SCM4OPT's name

    experiment_levels
        Index levels (and their values) that identify the experiment.
        These are added to the output (as the first levels).

    Returns
    -------
    :
        Output with our names, the experiment levels
        and `variable`, `region` and `unit` index levels, years as columns
    """
    by_name = data.droplevel(["region", "unit"])
    units = dict(
        zip(
            data.index.get_level_values("variable"), data.index.get_level_values("unit")
        )
    )
    rows = [by_name.loc[supported[v]].to_numpy() for v in requested]
    index = pd.MultiIndex.from_tuples(
        [
            (*experiment_levels.values(), v, "World", units[supported[v]])
            for v in requested
        ],
        names=[*experiment_levels.keys(), *INPUT_TIMESERIES_LEVELS],
    )
    return pd.DataFrame(rows, index=index, columns=list(data.columns))


def get_inputs(
    inp: pd.DataFrame, units: Mapping[str, str], *, callable_name: str
) -> pd.DataFrame:
    """
    Get the input timeseries SCM4OPT's interface takes, converted to its units

    Parameters
    ----------
    inp
        Input of one experiment
        (`variable`, `region` and `unit` index levels, years as columns)

    units
        Variables to get and the unit to convert each one to

    callable_name
        Name of the callable that needs the conversion (used in error messages)

    Returns
    -------
    :
        The timeseries of `units`' variables, in that order and in those units
        (`variable`, `region` and `unit` index levels, integer years as columns)

    Raises
    ------
    ValueError
        The input doesn't have exactly one timeseries of each variable
    """
    variables = inp.index.get_level_values("variable")
    rows = []
    for variable, unit in units.items():
        selected = inp[variables == variable].droplevel(
            [n for n in inp.index.names if n not in INPUT_TIMESERIES_LEVELS]
        )
        if selected.shape[0] != 1:
            msg = (
                f"Expected exactly one {variable} timeseries, "
                f"received {selected.shape[0]}"
            )
            raise ValueError(msg)

        from_unit = selected.index.get_level_values("unit")[0]
        factor = (
            1.0
            if from_unit == unit
            else _conversion_factor(from_unit, unit, callable_name=callable_name)
        )
        rows.append(
            selected.reorder_levels(list(INPUT_TIMESERIES_LEVELS))
            .rename({from_unit: unit}, level="unit")
            .astype(float)
            * factor
        )

    out = pd.concat(rows)
    out.columns = [int(y) for y in out.columns]
    return out


def _conversion_factor(from_unit: str, to_unit: str, *, callable_name: str) -> float:
    openscm_units = import_optional_dependency(
        "openscm_units",
        requirement="openscm-units",
        callable_name=callable_name,
        extra="scm4opt-v4",
    )
    return float(
        openscm_units.unit_registry.Quantity(1.0, from_unit).to(to_unit).magnitude
    )


def get_experiment_levels(inp: pd.DataFrame) -> dict[str, object]:
    """
    Get the index levels (and values) that identify an experiment

    Parameters
    ----------
    inp
        Input for one experiment

    Returns
    -------
    :
        Every index level other than the timeseries levels, with its (single) value
    """
    return {
        str(name): inp.index.get_level_values(i)[0]
        for i, name in enumerate(inp.index.names)
        if name not in INPUT_TIMESERIES_LEVELS
    }
