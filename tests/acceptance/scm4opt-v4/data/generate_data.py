# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "scm4opt>=4.3.0",
# ]
# ///
"""
Generate the acceptance data for the SCM4OPT adapters

Runs SCM4OPT(PY) for the first members of its RCMIP phase 3 ensemble
along an independent route to the adapters':
SCM4OPT's own RCMIP phase 3 driver and export (as used for its RCMIP phase 3
submission) for the CO2-only experiments, and its energy balance model (DOECLIM)
directly for the ERF-driven experiments.
This script must never import `openscm_runner` (nor `scm4opt.api`,
the interface the adapters use).

Run from this directory with
`SCM4OPT_DATA=/path/to/SCM4OPT_PY_DAT uv run --script generate_data.py`.
`SCM4OPT_DATA` is SCM4OPT's input data (https://doi.org/10.5281/zenodo.24734703),
which has the RCMIP phase 3 inputs of the CO2-only experiments.

Each case's directory gets `input.csv` (except for the ERF-driven case,
whose input is given) and `expected-output.csv`.
"""

from __future__ import annotations

import os
import shlex
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

HERE = Path(__file__).parent
N_MEMBERS = 3
"""Members to run (the first ones of the ensemble)"""

INDEX = ["scenario", "variable", "region", "unit"]

ERF_VARIABLES = {
    # our name: SCM4OPT's (RCMIP phase 3) name
    "Surface Air Temperature Change": "Surface Air Temperature Change",
    "Surface Ocean Temperature Change": "Surface Ocean Temperature Change",
    "Effective Radiative Forcing": "Effective Radiative Forcing",
    "Heat Uptake": "Heat Uptake",
    "Heat Content|Ocean": "Heat Content|Ocean",
}
CO2_ONLY_VARIABLES = {
    "Surface Air Temperature Change": "Surface Air Temperature Change",
    "Effective Radiative Forcing": "Effective Radiative Forcing",
    "Effective Radiative Forcing|CO2": "Effective Radiative Forcing|Anthropogenic|CO2",
    "Heat Uptake": "Heat Uptake",
    "Atmospheric Concentrations|CO2": "Atmospheric Concentrations|CO2",
    "Carbon Pool|Land": "Carbon Pool|Land",
    "Carbon Pool|Ocean": "Carbon Pool|Ocean",
}


def members() -> list[tuple[str, list[str]]]:
    """The first members of the package's member list: (ID, model options)"""
    # Lazy import so tests load (scm4opt isn't in every tests' environment)
    from scm4opt.core.config import PACKAGE_DATA_DIR  # noqa: PLC0415

    lines = (PACKAGE_DATA_DIR / "ensemble" / "rcmip_unc.txt").read_text().splitlines()
    out = []
    for line in lines[:N_MEMBERS]:
        flags = shlex.split(line)
        case = next(f.split("=", 1)[1] for f in flags if f.startswith("--case="))
        out.append((case, flags))

    return out


def annual_rows(rep, t, cfg, variables, *, labels):
    """
    The RCMIP phase 3 export rows of the variables, under our names

    labels: (scenario, ensemble member ID) of the rows
    """
    # Lazy import so tests load (scm4opt isn't in every tests' environment)
    from scm4opt.io.report import rcmip_rows  # noqa: PLC0415

    scenario, member_id = labels
    rows = rcmip_rows(rep, SimpleNamespace(cfg=cfg, t=t), r_compat=False).set_index(
        "variable"
    )
    years = [c for c in rows.columns if str(c).isdigit()]
    out = []
    for ours, theirs in variables.items():
        values = rows.loc[theirs, years].astype(float)
        out.append(
            pd.Series(
                values.to_numpy(),
                index=[int(y) for y in years],
                name=(scenario, ours, "World", rows.loc[theirs, "unit"], member_id),
            )
        )

    return out


def erf_case() -> None:
    """ERF-driven from equilibrium: DOECLIM driven by the total ERF directly"""
    # Lazy import so tests load (scm4opt isn't in every tests' environment)
    from scm4opt.core.config import config_from_flags  # noqa: PLC0415
    from scm4opt.io.inputs import TimeAxis  # noqa: PLC0415
    from scm4opt.io.report import total_heat_uptake  # noqa: PLC0415
    from scm4opt.physics.doeclim import load_doeclim_params  # noqa: PLC0415
    from scm4opt.scenarios import forward  # noqa: PLC0415

    directory = HERE / "erf-driven-from-equilibrium"
    inputs = pd.read_csv(directory / "input.csv").set_index(INDEX)
    rows = []
    for (scenario, *_), erf in inputs.iterrows():
        years = [int(y) for y in erf.index]
        t = TimeAxis(years[0], years[-1], 5)
        # Each year's ERF over its six steps
        ftot = np.repeat(erf.to_numpy(dtype=float), 6)
        for member_id, flags in members():
            cfg = config_from_flags(flags)
            p = load_doeclim_params(cfg, t.n)
            out = forward.run_erf(cfg, ftot, p)
            rep = {
                k: out[k]
                for k in (
                    "scm_tatm",
                    "scm_sst",
                    "doe_heatflux",
                    "doe_heatcontent",
                    "erf_tot",
                )
            }
            rep["doe_heatflux_tot"] = total_heat_uptake(out, p)
            rows += annual_rows(
                rep, t, cfg, ERF_VARIABLES, labels=(scenario, member_id)
            )

    _write(rows, directory / "expected-output.csv")


def rcmip3_case(directory_name, experiments, variable, unit, first_year=1850):
    """CO2-only experiments: SCM4OPT's RCMIP phase 3 runs (with standard options)"""
    # Lazy import so tests load (scm4opt isn't in every tests' environment)
    from scm4opt.core.config import config_from_flags  # noqa: PLC0415
    from scm4opt.io.inputs import load_inputs  # noqa: PLC0415
    from scm4opt.io.report import build_report  # noqa: PLC0415
    from scm4opt.physics.doeclim import load_doeclim_params  # noqa: PLC0415
    from scm4opt.scenarios import forward  # noqa: PLC0415
    from scm4opt.scenarios.rcmip3_data import RCMIP3_STANDARD_OPTIONS  # noqa: PLC0415

    dat_dir = Path(os.environ["SCM4OPT_DATA"])
    directory = HERE / directory_name
    input_rows, rows = [], []
    for name, last_year, input_from in experiments:
        for k, (member_id, flags) in enumerate(members()):
            cfg = config_from_flags(
                [
                    "--scen=rcmip3",
                    f"--rname={name}",
                    *RCMIP3_STANDARD_OPTIONS.get(name, "").split(),
                    *flags,
                    f"--dat_dir={dat_dir}",
                ]
            )
            inp = forward.apply_co2_pi(
                forward.apply_co2_ramp(forward.apply_co2_emissions(load_inputs(cfg)))
            )
            if inp.conc is not None and inp.t.last_year == last_year:
                # An input ending in last_year: the CO2 of the year's remaining steps
                # continues its last annual change (the RCMIP phase 3 input files of
                # 1pctCO2 carry on past 2100)
                years = {str(y) for y in range(inp.t.first_year, last_year + 1)}
                inp.t.extend_tail(inp.conc.D_CO2, years)
            if k == 0:
                input_rows.append(
                    input_from(inp, last_year).rename((name, variable, "World", unit))
                )
            out = forward.run(inp.cfg, inp)
            rep = build_report(out, inp, load_doeclim_params(inp.cfg, inp.t.n))
            for s in annual_rows(
                rep, inp.t, inp.cfg, CO2_ONLY_VARIABLES, labels=(name, member_id)
            ):
                rows.append(s.loc[first_year:last_year])

    _write(input_rows, directory / "input.csv", index=INDEX)
    _write(rows, directory / "expected-output.csv")


def co2_concentrations(inp, last_year):
    """The CO2 concentrations of an RCMIP phase 3 input, at the start of each year"""
    # Lazy import so tests load (scm4opt isn't in every tests' environment)
    from scm4opt.scenarios import forward  # noqa: PLC0415

    co2_0 = forward.load_params(inp.cfg, inp.t.n)["chem"].co2_0
    years = range(inp.t.first_year, last_year + 1)
    return pd.Series(
        [inp.conc.D_CO2[inp.t.index(str(y))] + co2_0 for y in years], index=list(years)
    )


def fossil_co2_emissions(inp, last_year):
    """The fossil CO2 emissions of an RCMIP phase 3 input [Mt CO2/yr]"""
    co2 = inp.gi("co2")
    years = range(inp.t.first_year, last_year + 1)
    per_step = [inp.eind[inp.t.index(str(y)), co2] for y in years]
    # GtC per step -> Mt CO2/yr, as the RCMIP phase 3 inputs were converted
    return pd.Series(np.array(per_step) * 6 / 0.000272908, index=list(years))


def _write(rows, path, index=None):
    df = pd.DataFrame(rows)
    df.index = pd.MultiIndex.from_tuples(
        df.index, names=index or [*INDEX, "ensemble_member"]
    )
    df.to_csv(path, float_format="%.10g")
    print(f"wrote {path} ({df.shape[0]} timeseries, {df.shape[1]} years)")


if __name__ == "__main__":
    erf_case()
    rcmip3_case(
        "co2-concentration-driven-from-cmip7-pre-industrial",
        [
            ("1pctCO2", 2100, co2_concentrations),
            ("abrupt-4xCO2", 2100, co2_concentrations),
        ],
        "Atmospheric Concentrations|CO2",
        "ppm",
    )
    rcmip3_case(
        "co2-emission-driven-from-cmip7-pre-industrial",
        [("esm-flat10", 2169, fossil_co2_emissions)],
        "Emissions|CO2|Fossil",
        "Mt CO2/yr",
    )
