"""
Inputs, protocol and runner for AR6-style emissions-driven runs starting in 1750

This is the setup integrated assessment and sea-level workflows
(e.g. FACTS) have historically used:
AR6-style emissions, history and scenario joined, from 1750,
with each model starting from its AR6 (CMIP6-era) 1750 state.
It isn't a CMIP experiment (compare
[openscm_runner.cmip_pre_industrial_branch][], which branches off piControl).

Only an emissions-driven version exists for now.
Concentration-driven and esm-style versions could follow.
"""

from .inputs import (
    AR6_EMISSIONS_INPUT_1750_START_VARIABLES,
    START_YEAR,
    AR6EmissionsInput1750Start,
    verify_ar6_emissions_input_1750_start,
)
from .running import (
    AdapterAR6EmissionsInput1750Start,
    run_ar6_emissions_input_1750_start,
)

__all__ = [
    "AR6_EMISSIONS_INPUT_1750_START_VARIABLES",
    "START_YEAR",
    "AR6EmissionsInput1750Start",
    "AdapterAR6EmissionsInput1750Start",
    "run_ar6_emissions_input_1750_start",
    "verify_ar6_emissions_input_1750_start",
]
