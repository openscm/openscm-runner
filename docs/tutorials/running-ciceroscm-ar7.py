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
# # Running CICERO-SCM AR7
#
# This tutorial runs the CICERO-SCM AR7 emissions-driven adapter for one
# CMIP7 scenario. It follows the same pattern as the other runner tutorials:
#
# 1. load a wide AR7 emissions dataframe
# 1. identify and verify all model resources
# 1. choose an explicit scenario policy and adapter configuration
# 1. call `run_ar7_scenarios` and inspect the outputs
#
# The AR7 history, forcing and land-use choices are still under discussion.
# The settings below match the repository's provisional diagnostic; they are
# an example of configuring a run, not an approved scientific configuration.
# The run uses only one posterior member to keep it quick, so its outputs are
# illustrative and are not a representative calibrated distribution.
#
# ## Prerequisites
#
# From the repository root, install the CICERO extra and generate the example
# scenario input:
#
# ```sh
# uv sync --extra ciceroscm
# uv run --script tests/test-data/ar7-scenarios/generate_data.py --scenario-code l
# ```
#
# The first run downloads checksum-verified posterior and RCMIP resources.
# CICERO-SCM 2.1.5 is required. Run this notebook or script from a checkout
# of the repository.

# %% [markdown]
# ## Imports

# %%
import hashlib
import importlib.util
from pathlib import Path

import pandas as pd

from openscm_runner import OutputSpecs, run_ar7_scenarios
from openscm_runner.adapters.ciceroscm_ar7 import (
    CiceroAR7ScenarioAdapter,
    CiceroAdapterConfiguration,
    CiceroResources,
    CiceroScenarioPolicy,
)
from openscm_runner.adapters.ciceroscm_ar7.emissions import read_gaspam

# %% [markdown]
# ## Locate the example data and acquisition helpers
#
# The example uses the same pinned resources as the opt-in CICERO AR7
# diagnostic. The small helper modules below are part of the repository's
# tests; they download resources only when absent and verify their published
# checksums.

# %%
REPO_ROOT = next(
    path
    for path in (Path.cwd(), *Path.cwd().parents)
    if (path / "pyproject.toml").exists()
)
TEST_DATA = REPO_ROOT / "tests" / "test-data"
ACCEPTANCE = REPO_ROOT / "tests" / "acceptance" / "ciceroscm-ar7"
CACHE_DIR = Path.home() / ".cache" / "openscm-runner" / "ciceroscm-ar7"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


def load_module(name, path):
    """Load one of the test suite's standalone acquisition helpers."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load acquisition helper {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


calibration = load_module(
    "cicero_tutorial_calibration", ACCEPTANCE / "calibration.py"
)
rcmip = load_module("cicero_tutorial_rcmip", TEST_DATA / "rcmip3" / "acquire.py")
shared_resources = rcmip.acquire_rcmip3(CACHE_DIR)

# %% [markdown]
# ## Configure CICERO-SCM and its inputs
#
# The resources are explicit: the adapter does not discover defaults or
# substitute files. Their expected hashes identify the exact files used by
# this example. In particular, the gas table is from CICERO-SCM 2.1.5.

# %%
cicero_data = (
    REPO_ROOT
    / "src"
    / "openscm_runner"
    / "adapters"
    / "ciceroscm_ar7"
    / "data"
)

resources = CiceroResources(
    posterior=calibration.acquire_posterior(CACHE_DIR),
    gaspam=calibration.acquire_gaspam(CACHE_DIR),
    historical_emissions=shared_resources["emissions"],
    historical_concentrations=rcmip.acquire_scenariomip_concentrations(CACHE_DIR),
    natural_ch4=(
        cicero_data
        / "natemis_CH4_ode_method_from_March2026_vupdate_2024_WMO_added_new.txt"
    ),
    natural_n2o=(
        cicero_data
        / "natemis_N2O_ode_method_from_March2026_vupdate_2024_WMO_added_new.txt"
    ),
    natural_forcing=shared_resources["forcing"],
)

expected_hashes = {
    "posterior": calibration.POSTERIOR_SHA256,
    "gaspam": calibration.GASPAM_SHA256,
    "historical_emissions": rcmip.MEMBERS["emissions"][1],
    "historical_concentrations": rcmip.SCENARIOMIP_SHA256,
    "natural_ch4": "cce7e8210ca06369f00ac49d0f58878c00cb36005aea26d12e0957b5dd8433ea",
    "natural_n2o": "d39c5a927a2d5bb08ce0fa794f8ef51c06a9c8bd593446359d765ecc3c361632",
    "natural_forcing": rcmip.MEMBERS["forcing"][1],
}
resources.verify_sha256(expected_hashes)

# %% [markdown]
# The policy makes the interpretation choices visible. Here, historical
# emissions supply the overlapping 2023 boundary, the RCMIP historical
# concentration series is selected explicitly, and the diagnostic's
# per-component boundary tolerance is used. These are provisional choices,
# not settled AR7 definitions.

# %%
policy = CiceroScenarioPolicy(
    history_selection={"Scenario": "historical", "Region": "World"},
    concentration_selection={
        "Scenario": "scen7-M",
        "Region": "World",
        "Model": "IMAGE 3.4",
    },
    boundary_tolerances={
        component: (1e-12, 0.0) for component in read_gaspam(resources.gaspam)
    },
    boundary_owner="history",
    emissions_start_year=1850,
    natural_emissions_start_year=1750,
)

configuration = CiceroAdapterConfiguration(
    resources=resources,
    policy=policy,
    expected_resource_sha256=expected_hashes,
    n_workers=1,
    testing_only_n_members=1,
    model_version="2.1.5",
)

# %% [markdown]
# ## Load an AR7 scenario
#
# The generated scenario data is a wide dataframe with `model`, `scenario`,
# `region`, `variable` and `unit` index levels and annual year columns. The
# input file is verified against the hash documented with the generated data.

# %%
scenario_path = TEST_DATA / "ar7-scenarios" / "ar7-l.csv"
scenario_sha256 = "72796e4abd7a745d4eb18775fe60a0a9ccd44f31e7fc17515e3379a0a485a4eb"
actual_sha256 = hashlib.sha256(scenario_path.read_bytes()).hexdigest()
if actual_sha256 != scenario_sha256:
    raise ValueError(f"AR7 scenario SHA-256 mismatch: {scenario_path}")

ar7_scenario = pd.read_csv(scenario_path)
ar7_scenario = ar7_scenario.set_index(
    ["model", "scenario", "region", "variable", "unit"]
)
ar7_scenario.columns = pd.Index([int(year) for year in ar7_scenario.columns])
ar7_scenario

# %% [markdown]
# ## Run the scenario
#
# Request a few commonly inspected outputs. `raise_if_any_failed()` surfaces
# failures from the adapter or model instead of treating partial results as a
# successful run.

# %%
output_specs = OutputSpecs(
    output_variables=(
        "Surface Air Temperature Change",
        "Atmospheric Concentrations|CO2",
        "Effective Radiative Forcing|Anthropogenic",
    )
)

results = run_ar7_scenarios(
    (ar7_scenario,),
    adapters=(CiceroAR7ScenarioAdapter(configuration),),
    output_specs=output_specs,
)
results.raise_if_any_failed()

(scenario_output,) = results[0].outputs
scenario_output.as_df()
