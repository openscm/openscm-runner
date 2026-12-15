"""Translate CICERO-SCM distribution outputs into runner results."""

from __future__ import annotations

import pandas as pd

from openscm_runner.output import EnsembleMemberResult, OpenSCMRunnerOutput
from openscm_runner.output_specs import OutputSpecs

from .scenario import _finite

OUTPUT_UNITS = {
    "Surface Air Temperature Change": "K",
    "Surface Air Ocean Blended Temperature Change": "K",
    "Effective Radiative Forcing|Anthropogenic": "W/m^2",
    "Atmospheric Concentrations|CO2": "ppm",
    "Effective Radiative Forcing|Anthropogenic|Aerosol": "W/m^2",
    "Heat Content|Ocean": "ZJ",
    "Atmospheric Concentrations|CH4": "ppb",
    "Heat Uptake": "W/m^2",
    "Effective Radiative Forcing|Anthropogenic|CO2": "W/m^2",
    "Effective Radiative Forcing|Greenhouse Gases": "W/m^2",
    "Atmospheric Concentrations|N2O": "ppb",
    "Effective Radiative Forcing|Anthropogenic|CH4": "W/m^2",
    "Effective Radiative Forcing|Anthropogenic|N2O": "W/m^2",
    "Effective Radiative Forcing|Anthropogenic|Ozone|Tropospheric Contribution": "W/m^2",
}
"""CICERO output variables and their public units"""

_NATIVE_OUTPUT_UNITS = {**OUTPUT_UNITS, "Heat Uptake": "ZJ / yr"}
_NATIVE_HEAT_UPTAKE_TO_W_M2 = 1e21 / (5.1e14 * 365.0 * 86400)


def translate_outputs(
    result: pd.DataFrame,
    inputs: tuple[pd.DataFrame, ...],
    metadata: list[dict[str, object]],
    member_ids: tuple[object, ...],
    output_specs: OutputSpecs,
) -> tuple[OpenSCMRunnerOutput, ...]:
    """
    Translate native distribution outputs into per-experiment member results

    Heat Uptake is converted from ZJ/year to W/m^2 using Earth's surface area.

    Parameters
    ----------
    result
        Native distribution output

    inputs
        Input frames in experiment order, defining output years

    metadata
        Scenario metadata for each input

    member_ids
        Posterior identities in their intended order

    output_specs
        Requested public output variables

    Returns
    -------
    :
        One output per input, containing a result for each member
    """
    required = {"scenario", "run_id", "variable", "region", "unit", "climate_model"}
    if not required.issubset(result.columns) or not result.columns.is_unique:
        msg = "CICERO output is missing metadata or has duplicate columns"
        raise ValueError(msg)
    expected_keys = {
        (f"scenario-{index}", str(member), variable)
        for index in range(len(inputs))
        for member in member_ids
        for variable in output_specs.output_variables
    }
    actual_keys = {
        (str(scenario), str(member), str(variable))
        for scenario, member, variable in zip(
            result["scenario"],
            result["run_id"],
            result["variable"],
            strict=True,
        )
    }
    unexpected = actual_keys - expected_keys
    if unexpected:
        msg = f"CICERO output has unexpected series: {sorted(unexpected)!r}"
        raise ValueError(msg)
    outputs: list[OpenSCMRunnerOutput] = []
    for position, (frame, meta) in enumerate(zip(inputs, metadata, strict=True)):
        members: list[EnsembleMemberResult] = []
        for member in member_ids:
            member_id = str(member)
            try:
                data = _translate_member(result, frame, meta, position, member, output_specs)
            except Exception as exc:
                members.append(EnsembleMemberResult.from_failure(member_id, exc))
            else:
                members.append(EnsembleMemberResult.from_success(member_id, data))
        outputs.append(OpenSCMRunnerOutput(tuple(members)))
    return tuple(outputs)


def _translate_member(
    result: pd.DataFrame,
    frame: pd.DataFrame,
    metadata: dict[str, object],
    position: int,
    member: object,
    specs: OutputSpecs,
) -> pd.DataFrame:
    selected = result.loc[
        (result["scenario"] == f"scenario-{position}")
        & (result["run_id"].astype(str) == str(member))
    ]
    keys = []
    values = []
    for variable in specs.output_variables:
        row = selected.loc[selected["variable"] == variable]
        if len(row) != 1:
            msg = (
                f"CICERO output for member {member!r} has "
                f"{len(row)} series for {variable!r}; expected one"
            )
            raise ValueError(msg)
        if row["region"].iloc[0] != "World":
            msg = "CICERO returned an unexpected output region"
            raise ValueError(msg)
        if row["climate_model"].iloc[0] != "CICERO-SCM-PY":
            msg = "CICERO returned an unexpected climate_model"
            raise ValueError(msg)
        if row["unit"].iloc[0] != _NATIVE_OUTPUT_UNITS[variable]:
            msg = f"Unexpected CICERO unit for {variable}"
            raise ValueError(msg)
        if not set(frame.columns).issubset(row.columns):
            msg = "CICERO output is missing scenario years"
            raise ValueError(msg)
        numeric = _finite(row.loc[:, frame.columns], "CICERO output")
        if variable == "Heat Uptake":
            numeric = numeric * _NATIVE_HEAT_UPTAKE_TO_W_M2
        keys.append(
            (*metadata.values(), "CICERO-SCM-PY", "World", variable, OUTPUT_UNITS[variable])
        )
        values.append(numeric.iloc[0].tolist())
    return pd.DataFrame(
        values,
        index=pd.MultiIndex.from_tuples(
            keys, names=[*metadata, "climate_model", "region", "variable", "unit"]
        ),
        columns=frame.columns.copy(),
        dtype=float,
    )