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
# # Running MAGICC AR6
#
# Here we show how run MAGICC in its AR6 probabilistic configuration
# (MAGICC v7.5.3 with the 600-member AR6 probabilistic distribution)
# for two kinds of experiment:
#
# - an idealised run: ERF-driven, starting from equilibrium
# - two AR6 scenarios
#
# Every experiment follows the same pattern:
#
# 1. make the inputs (a tuple of dataframes, one per experiment)
# 1. make an adapter for the model
# 1. call the experiment's `run_*` function,
#    which checks the inputs, runs each adapter and collects the results
#
# The AR6 scenario inputs come from the data we use in our tests
# (`tests/test-data` in the repository).

# %% [markdown]
# ## Imports

# %%
import os
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pandas_openscm

from openscm_runner import (
    OutputSpecs,
    run_ar6_scenarios,
    run_erf_driven_from_equilibrium,
)
from openscm_runner.adapters.magicc_ar6 import (
    MAGICCAR6AdapterAR6Scenario,
    MAGICCAR6AdapterConfiguration,
    MAGICCAR6AdapterERFDrivenFromEquilibrium,
)

# %% [markdown]
# ## Setup

# %%
# Adds the `.openscm` accessor to dataframes, which we use for plotting
pandas_openscm.register_pandas_accessors()

# %% [markdown]
# ## Getting MAGICC
#
# MAGICC and the AR6 probabilistic distribution don't ship with openscm-runner,
# so we have to tell the adapters where they are.
# The configuration below gets them from environment variables.
# See the docstring of `MAGICCAR6AdapterConfiguration`
# for the full set of options and details.
#
# The same configuration can be used for every MAGICC AR6 adapter.
# We run several copies of MAGICC at once to speed things up (`n_workers`).

# %% editable=true slideshow={"slide_type": ""}
# If we're building these docs on Read the Docs (or in CI),
# other than for a release, we only run 10 of the 600 ensemble members
# to keep compute time low.
# You will likely want to skip this step when running yourself.
n_members = None
if (
    os.environ.get("READTHEDOCS", "False") == "True"
    # Release builds are "tag" builds
    and os.environ.get("READTHEDOCS_VERSION_TYPE") != "tag"
):
    n_members = 10
    print(
        f"WARNING: only running {n_members} of the AR6 distribution's "
        "600 ensemble members to keep compute time low, "
        "so the results shown are just illustrative"
    )

# %% editable=true slideshow={"slide_type": ""}
configuration = MAGICCAR6AdapterConfiguration.from_environment(
    n_workers=os.cpu_count() or 1,
    testing_only_n_members=n_members,
)

# %% [markdown] editable=true slideshow={"slide_type": ""}
# ## Helpers
#
# The test data lives in the repository.

# %% editable=true slideshow={"slide_type": ""}
REPO_ROOT = next(
    p for p in (Path.cwd(), *Path.cwd().parents) if (p / "pyproject.toml").exists()
)
TEST_DATA = REPO_ROOT / "tests" / "test-data"


# %% [markdown]
# ## ERF-driven, from equilibrium
#
# A simple idealised experiment:
# the model starts in (climate) equilibrium
# and the only input is total effective radiative forcing (ERF).
# The adapter applies the ERF as given
# and the input can start in any year.
#
# Here we do two experiments:
#
# - an abrupt step in ERF to 3.93 W/m^2
#   (AR6's best estimate of the ERF from doubling CO<sub>2</sub>),
#   held constant for 500 years
# - a linear increase in ERF of 3.93 W/m^2 every 70 years
#   (roughly how long CO<sub>2</sub> takes to double in 1pctCO2),
#   for 200 years
#
# This also illustrates that the experiments don't have to be the same length.


# %%
def make_erf(experiment, values, years):
    """Make the input for one ERF-driven experiment"""
    return pd.DataFrame(
        [values],
        index=pd.MultiIndex.from_tuples(
            [(experiment, "Effective Radiative Forcing", "World", "W/m^2")],
            names=["scenario", "variable", "region", "unit"],
        ),
        columns=years,
    )


erf_2xco2 = 3.93
abrupt_years = np.arange(1850, 1850 + 500)
abrupt_erf = make_erf("abrupt-erf", np.full(abrupt_years.size, erf_2xco2), abrupt_years)

linear_years = np.arange(1850, 1850 + 200)
linear_erf = make_erf(
    "linear-erf",
    erf_2xco2 * (linear_years - linear_years[0] + 1) / 70,
    linear_years,
)
linear_erf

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
    adapters=(MAGICCAR6AdapterERFDrivenFromEquilibrium(configuration=configuration),),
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

# %% [markdown]
# The output ERF is the input ERF
# (the same for every ensemble member),
# the temperature and heat uptake responses
# differ across the ensemble.

# %%
for variable in erf_res.index.get_level_values("variable").unique():
    erf_res.loc[
        erf_res.index.get_level_values("variable") == variable
    ].openscm.plot_plume_after_calculating_quantiles(quantile_over="ensemble_member")
    plt.show()

# %% [markdown]
# ## AR6 scenarios
#
# AR6 scenarios are emissions scenarios from 2015,
# with the 52 species AR6 used.
# The adapter adds the history (from 1750), as AR6 did.
# Our test data has two scenarios:
# AIM/CGE 2.2 EN_NPi2020_900f
# and GCAM 5.3 NGFS2_Current Policies
# (AR6's illustrative "current policies" pathway).


# %%
def load_ar6_scenario(filename):
    """Load one of the AR6 scenario test data files"""
    out = pd.read_csv(TEST_DATA / "ar6-scenarios" / filename)
    out = out.set_index(["model", "scenario", "region", "variable", "unit"])
    out.columns = out.columns.astype(int)

    return out


ar6_scenarios = tuple(
    load_ar6_scenario(filename)
    for filename in (
        "ar6-aim-cge-2-2-en-npi2020-900f.csv",
        "ar6-gcam-5-3-ngfs2-current-policies.csv",
    )
)
ar6_scenarios[0]

# %% [markdown]
# As before, we run both scenarios in one call
# and get one output per scenario, in the same order.

# %%
results = run_ar6_scenarios(
    ar6_scenarios=ar6_scenarios,
    adapters=(MAGICCAR6AdapterAR6Scenario(configuration=configuration),),
    output_specs=OutputSpecs(
        output_variables=(
            "Effective Radiative Forcing",
            "Surface Air Temperature Change",
        )
    ),
)
results.raise_if_any_failed()
ar6_res = pd.concat([output.as_df() for output in results[0].outputs])

# %% [markdown]
# The outputs are MAGICC's own:
# relative to its pre-industrial reference (1750).

# %%
for variable in ar6_res.index.get_level_values("variable").unique():
    ar6_res.loc[
        ar6_res.index.get_level_values("variable") == variable
    ].openscm.plot_plume_after_calculating_quantiles(quantile_over="ensemble_member")
    plt.show()
