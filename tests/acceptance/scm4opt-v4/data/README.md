# Acceptance test data for the SCM4OPT adapters

SCM4OPT(PY) (the `scm4opt` package) with its RCMIP phase 3 calibration
(`rcmip3-constrained-500`), first three ensemble members.

## How the data is generated

The model team generates the data with
[`tools/openscm_runner/generate_acceptance_data.py`](https://github.com/SooClimate/SCM4OPT_PY/tree/main/tools/openscm_runner)
in SCM4OPT's repository (see its docstring for how to run it).
It never imports `openscm_runner`, nor `scm4opt.api` (the interface the adapters use):

- **ERF-driven from equilibrium**: SCM4OPT's energy balance model (DOECLIM)
  driven by the total ERF directly. The input (`input.csv`) is the same
  as for the MAGICC AR6 acceptance test (a ramp with an eruption and an abrupt step).
- **CO2-concentration-driven from CMIP7 pre-industrial** (1pctCO2, abrupt-4xCO2)
  and **CO2-emission-driven** (esm-flat10): SCM4OPT's RCMIP phase 3 runs
  of those experiments (its RCMIP phase 3 driver and export,
  as used for its RCMIP phase 3 submission),
  with their inputs from SCM4OPT's input data
  ([Zenodo](https://doi.org/10.5281/zenodo.24734703)).
  `input.csv` holds the CO2 concentrations or fossil CO2 emissions of those inputs
  (each year's value at the start of the year).
  As for any input ending in its last year, the CO2 of the last year's remaining
  1/6-year steps continues the last annual change.

Values are written with ten significant figures.
