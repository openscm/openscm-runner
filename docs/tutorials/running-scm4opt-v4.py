# ---
# jupyter:
#   jupytext:
#     text_representation:
#       extension: .py
#       format_name: percent
#       format_version: '1.3'
#       jupytext_version: 1.17.2
#   kernelspec:
#     display_name: Python 3 (ipykernel)
#     language: python
#     name: python3
# ---

# %% [markdown]
# # Running SCM4OPT v4
#
# Here we show how to run SCM4OPT(PY) with its RCMIP phase 3 calibration
# (500 ensemble members) for three kinds of experiment:
#
# - an idealised run: ERF-driven, starting from equilibrium
# - two CO<sub>2</sub>-concentration-driven runs branching off CMIP7 pre-industrial
#   (1pctCO2 and abrupt-4xCO2)
# - a CO<sub>2</sub>-emission-driven run branching off CMIP7 pre-industrial
#   (esm-flat10)
#
# Every experiment follows the same pattern:
#
# 1. make the inputs (a tuple of dataframes, one per experiment)
# 1. make an adapter for the model
# 1. call the experiment's `run_*` function,
#    which checks the inputs, runs each adapter and collects the results

# %% [markdown]
# ## Imports

# %%
import os

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pandas_openscm

from openscm_runner import (
    OutputSpecs,
    run_co2_concentration_driven_from_cmip7_pre_industrial,
    run_co2_emission_driven_from_cmip7_pre_industrial,
    run_erf_driven_from_equilibrium,
)
from openscm_runner.adapters.scm4opt_v4 import (
    SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial,
    SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial,
    SCM4OPTAdapterConfiguration,
    SCM4OPTAdapterERFDrivenFromEquilibrium,
)

# %% [markdown]
# ## Setup

# %%
# Adds the `.openscm` accessor to dataframes, which we use for plotting
pandas_openscm.register_pandas_accessors()

# %% [markdown]
# ## Getting SCM4OPT
#
# SCM4OPT is a pure-Python package on PyPI ([scm4opt](https://pypi.org/project/scm4opt/))
# and ships with its calibration and input data,
# so installing the `scm4opt-v4` extra is all that is needed
# (no downloads or tokens):
#
# ```sh
# pip install 'openscm-runner[scm4opt-v4]'
# ```
#
# The calibration is fixed by the adapters
# (the same experiment always gives the same answer).
# The configuration only controls how the ensemble is run.
# See the docstring of `SCM4OPTAdapterConfiguration` for details.
# The same configuration can be used for every SCM4OPT adapter.
# We run several ensemble members at once to speed things up (`n_workers`).

# %% editable=true slideshow={"slide_type": ""}
# If we're building these docs on Read the Docs (or in CI),
# other than for a release, we only run 50 of the 500 ensemble members
# to keep compute time low.
# You will likely want to skip this step when running yourself.
n_members = None
if (
    os.environ.get("READTHEDOCS", "False") == "True"
    # Release builds are "tag" builds
    and os.environ.get("READTHEDOCS_VERSION_TYPE") != "tag"
):
    n_members = 50
    print(
        f"WARNING: only running {n_members} of the calibration's "
        "500 ensemble members to keep compute time low, "
        "so the results shown are just illustrative"
    )

# %% editable=true slideshow={"slide_type": ""}
configuration = SCM4OPTAdapterConfiguration(
    n_workers=os.cpu_count() or 1,
    testing_only_n_members=n_members,
)


# %% [markdown]
# ## Helpers


# %%
def make_input(experiment, variable, unit, values, years):
    """Make the input for one experiment with a single timeseries"""
    return pd.DataFrame(
        [values],
        index=pd.MultiIndex.from_tuples(
            [(experiment, variable, "World", unit)],
            names=["scenario", "variable", "region", "unit"],
        ),
        columns=years,
    )


def plot_plumes(res):
    """Plot the ensemble plume of each variable in `res`"""
    for variable in res.index.get_level_values("variable").unique():
        res.loc[
            res.index.get_level_values("variable") == variable
        ].openscm.plot_plume_after_calculating_quantiles(
            quantile_over="ensemble_member"
        )
        plt.show()


# %% [markdown]
# ## ERF-driven, from equilibrium
#
# A simple idealised experiment:
# the model starts in (climate) equilibrium
# and the only input is total effective radiative forcing (ERF).
# Only SCM4OPT's energy balance model (DOECLIM) runs:
# the ERF is applied as given (without efficacy)
# and the input can start in any year.
#
# As in the MAGICC AR6 tutorial, we do two experiments:
#
# - an abrupt step in ERF to 3.93 W/m^2
#   (AR6's best estimate of the ERF from doubling CO<sub>2</sub>),
#   held constant for 500 years
# - a linear increase in ERF of 3.93 W/m^2 every 70 years, for 200 years

# %%
erf_2xco2 = 3.93
abrupt_years = np.arange(1850, 1850 + 500)
abrupt_erf = make_input(
    "abrupt-erf",
    "Effective Radiative Forcing",
    "W/m^2",
    np.full(abrupt_years.size, erf_2xco2),
    abrupt_years,
)

linear_years = np.arange(1850, 1850 + 200)
linear_erf = make_input(
    "linear-erf",
    "Effective Radiative Forcing",
    "W/m^2",
    erf_2xco2 * (linear_years - linear_years[0] + 1) / 70,
    linear_years,
)

# %% [markdown]
# We run both experiments in one call.
# The results contain one result per adapter
# (here we only have one adapter),
# each with one output per input, in the same order as the inputs.
# `raise_if_any_failed` raises if anything went wrong
# (either an adapter or any of its ensemble members failed).

# %%
results = run_erf_driven_from_equilibrium(
    erf=(abrupt_erf, linear_erf),
    adapters=(SCM4OPTAdapterERFDrivenFromEquilibrium(configuration=configuration),),
    output_specs=OutputSpecs(
        output_variables=(
            "Effective Radiative Forcing",
            "Surface Air Temperature Change",
            "Heat Uptake",
        )
    ),
)
results.raise_if_any_failed()
erf_res = pd.concat([output.as_df() for output in results[0].outputs])
erf_res

# %%
plot_plumes(erf_res)

# %% [markdown]
# ## CO<sub>2</sub>-concentration-driven, from CMIP7 pre-industrial
#
# These experiments branch off CMIP7 pre-industrial (1850)
# and the only input is the CO<sub>2</sub> concentration.
# Everything else is held at SCM4OPT's pre-industrial state
# (that of its RCMIP phase 3 piControl run),
# with no natural forcing and no land-use change.
# The full coupled model runs, including its atmospheric chemistry,
# so CO<sub>2</sub>-driven warming also changes e.g. the tropospheric ozone forcing.
# See the docstring of
# `openscm_runner.adapters.scm4opt_v4.cmip_pre_industrial_branch`
# for how this state compares with CMIP7's.
#
# Here: 1pctCO2 (a 1 % per year increase from CMIP7's 1850 value)
# and abrupt-4xCO2, both for 150 years.

# %%
co2_pi = 284.29727  # CMIP7 1850 CO2 concentration (ppm)
co2_years = np.arange(1850, 1850 + 150)

one_pct = make_input(
    "1pctCO2",
    "Atmospheric Concentrations|CO2",
    "ppm",
    co2_pi * 1.01 ** (co2_years - co2_years[0]),
    co2_years,
)
abrupt_4x = make_input(
    "abrupt-4xCO2",
    "Atmospheric Concentrations|CO2",
    "ppm",
    np.full(co2_years.size, 4 * co2_pi),
    co2_years,
)

# %%
results = run_co2_concentration_driven_from_cmip7_pre_industrial(
    co2_concentrations=(one_pct, abrupt_4x),
    adapters=(
        SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial(
            configuration=configuration
        ),
    ),
    output_specs=OutputSpecs(
        output_variables=(
            "Effective Radiative Forcing|CO2",
            "Effective Radiative Forcing",
            "Surface Air Temperature Change",
        )
    ),
)
results.raise_if_any_failed()
conc_res = pd.concat([output.as_df() for output in results[0].outputs])

# %%
plot_plumes(conc_res)

# %% [markdown]
# ## CO<sub>2</sub>-emission-driven, from CMIP7 pre-industrial
#
# The same pre-industrial state, but driven by (fossil) CO<sub>2</sub> emissions,
# so the carbon cycle determines the CO<sub>2</sub> concentration.
# Here: esm-flat10, constant emissions of 10 GtC/yr for 150 years.

# %%
mt_co2_per_gtc = 44.009 / 12.011 * 1000
flat10 = make_input(
    "esm-flat10",
    "Emissions|CO2|Fossil",
    "Mt CO2/yr",
    np.full(co2_years.size, 10 * mt_co2_per_gtc),
    co2_years,
)

# %%
results = run_co2_emission_driven_from_cmip7_pre_industrial(
    co2_emissions=(flat10,),
    adapters=(
        SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial(
            configuration=configuration
        ),
    ),
    output_specs=OutputSpecs(
        output_variables=(
            "Atmospheric Concentrations|CO2",
            "Carbon Pool|Land",
            "Carbon Pool|Ocean",
            "Surface Air Temperature Change",
        )
    ),
)
results.raise_if_any_failed()
ems_res = results[0].outputs[0].as_df()

# %%
plot_plumes(ems_res)

# %% [markdown]
# The outputs are annual means
# (the ocean heat content, if requested, is the value at the start of the year).
# Temperatures and forcing are relative to SCM4OPT's pre-industrial state;
# concentrations and carbon pools are absolute.
