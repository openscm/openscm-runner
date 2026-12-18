"""
FaIR v2 adapters for assessment report (AR, e.g. AR6, AR7) scenarios
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

import pandas as pd

from openscm_runner.adapters.magicc_ar6.base import get_experiment_levels
from openscm_runner.ar_scenarios import (
    AdapterAR7Scenario,
    AR7Scenario,
    verify_ar7_scenarios,
)
from openscm_runner.output import OpenSCMRunnerOutput
from openscm_runner.output_specs import OutputSpecs

from .base import FaIRV2AdapterConfiguration, add_history, run_experiments
from .naming import (
    OUTPUT_VARIABLES,
    FaIROutput,
    get_output_variables,
    to_fair_emissions,
)
from .running import FaIRExperiment

AR7_SUPPORTED_OUTPUT_VARIABLES: tuple[str, ...] = tuple(OUTPUT_VARIABLES)
"""Outputs the AR7 scenario adapter can provide"""


def make_ar7_scenario_experiments(
    ar7_scenarios: tuple[AR7Scenario, ...],
    *,
    output_variables: Mapping[str, FaIROutput],
    history: pd.DataFrame,
) -> list[FaIRExperiment]:
    """
    Make the experiments to run AR7 scenarios

    The inputs aren't verified here (that's up to the adapter).

    Parameters
    ----------
    ar7_scenarios
        Scenarios to run (each one is exactly one scenario)

    output_variables
        Output variables to return: our name to how to get it from FaIR

    history
        Historical emissions to add in front of each scenario
        (see [add_history][openscm_runner.adapters.fair_v2.base.])

    Returns
    -------
    :
        One experiment per scenario, in the same order as `ar7_scenarios`.
        The output covers the scenario's years only.
    """
    experiments = []
    for scenario in ar7_scenarios:
        emissions = to_fair_emissions(scenario)
        experiments.append(
            FaIRExperiment(
                emissions=add_history(emissions, history=history),
                output_variables=output_variables,
                output_first_year=int(emissions.columns.min()),
                output_last_year=int(emissions.columns.max()),
                experiment_levels=get_experiment_levels(scenario),
            )
        )

    return experiments


@dataclass(frozen=True, kw_only=True)
class FaIRV2AdapterAR7Scenario:
    """
    FaIR v2 adapter for AR7 scenarios

    For experiment details, see
    [AdapterAR7Scenario][openscm_runner.ar_scenarios.running.].

    The scenario is run after the history published with the calibration
    (from 1750 up to the year before the scenario starts).
    We assume the scenario is already harmonised to that history,
    so the two are joined as they are.
    Solar and volcanic forcing are the calibration's,
    scaled by each member's `forcing_scale`.
    The output covers the scenario's years only.
    """

    supported_output_variables: ClassVar[frozenset[str]] = frozenset(
        AR7_SUPPORTED_OUTPUT_VARIABLES
    )
    """Output variables this adapter can provide"""

    configuration: FaIRV2AdapterConfiguration
    """Configuration to run with"""

    def __call__(
        self,
        ar7_scenarios: tuple[AR7Scenario, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """Run the experiments"""
        if self.configuration.run_checks:
            verify_ar7_scenarios(ar7_scenarios)

        experiments = make_ar7_scenario_experiments(
            ar7_scenarios,
            output_variables=get_output_variables(
                output_specs.output_variables, AR7_SUPPORTED_OUTPUT_VARIABLES
            ),
            history=self.configuration.load_history(),
        )

        return run_experiments(experiments, configuration=self.configuration)


if TYPE_CHECKING:
    # mypy checks that the adapters satisfy their protocols.
    # Nothing in here runs, so nothing is initialised.
    # The functions are just so mypy checks the assignment from one type to the other.
    def _check_ar7(adapter: FaIRV2AdapterAR7Scenario) -> AdapterAR7Scenario:
        return adapter
