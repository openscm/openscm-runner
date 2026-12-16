"""
Input definition

AR6-style emissions (the AR6 scenario species), starting in 1750.
"""

from __future__ import annotations

from typing import TypeAlias

import pandas as pd

from openscm_runner.ar_scenarios.inputs import AR6_SCENARIO_EMISSIONS_VARIABLES
from openscm_runner.verification import verify_wide_timeseries_inputs

START_YEAR = 1750
"""First year of the input (and of the runs)"""

AR6_EMISSIONS_INPUT_1750_START_VARIABLES: frozenset[str] = (
    AR6_SCENARIO_EMISSIONS_VARIABLES
)
"""
Variables required for runs driven by AR6-style emissions from 1750

The same 52 species as AR6 scenarios
([AR6_SCENARIO_EMISSIONS_VARIABLES][openscm_runner.ar_scenarios.inputs.]),
but covering history too (from [START_YEAR][(m).]),
rather than starting in 2015.

Emissions only: there is no natural forcing (solar, volcanic) in the input.
Each adapter applies its own natural forcing (see the protocol's docstring).
"""

AR6EmissionsInput1750Start: TypeAlias = pd.DataFrame
"""
AR6-style emissions, from 1750

[verify_ar6_emissions_input_1750_start][(m).] defines the shape.
"""


def verify_ar6_emissions_input_1750_start(
    inputs: tuple[AR6EmissionsInput1750Start, ...],
) -> None:
    """
    Verify that inputs are valid AR6-style emissions from 1750

    Parameters
    ----------
    inputs
        Inputs to verify (each one is exactly one experiment)

    Raises
    ------
    InvalidInputError
        An input is not valid AR6-style emissions from 1750
    """
    verify_wide_timeseries_inputs(
        inputs,
        input_name="AR6EmissionsInput1750Start",
        required_variables=AR6_EMISSIONS_INPUT_1750_START_VARIABLES,
        first_year=START_YEAR,
        # No cap on the last year
        last_year_at_most=None,
        timeseries_levels=("variable", "region", "unit"),
    )
    # Consistency with AR6 (CMIP6) history isn't checked (roadmap W05)
