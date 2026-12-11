"""
SCM4OPT adapter for ERF-driven experiments starting from equilibrium
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from openscm_runner.erf import ERF
from openscm_runner.output import OpenSCMRunnerOutput
from openscm_runner.output_specs import OutputSpecs

from .base import SCM4OPTAdapterConfiguration, SCM4OPTExperiment, run_experiments
from .naming import ERF_OUTPUT_VARIABLES, get_experiment_levels, get_input_timeseries


@dataclass(frozen=True, kw_only=True)
class SCM4OPTAdapterERFDrivenFromEquilibrium:
    """
    SCM4OPT adapter for ERF-driven experiments starting from equilibrium

    For experiment details, see
    [AdapterERFDrivenFromEquilibrium][openscm_runner.erf.running.].

    Only SCM4OPT's energy balance model (DOECLIM) runs:
    it starts from equilibrium (zero anomalies)
    and is driven by the total ERF as given (no efficacy is applied).
    Each year's ERF is applied over the whole year
    (SCM4OPT's six 1/6-year steps of that year),
    so a step change applies in full from the input's first year.
    """

    supported_output_variables: ClassVar[frozenset[str]] = frozenset(
        ERF_OUTPUT_VARIABLES
    )
    """Output variables this adapter can provide"""

    configuration: SCM4OPTAdapterConfiguration
    """Configuration to run with"""

    def __call__(
        self,
        erf: tuple[ERF, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """
        Run the experiments

        Adapters don't have to verify the inputs (the `run_*` function does).

        Parameters
        ----------
        erf
            Inputs to run (each element is exactly one experiment)

        output_specs
            Outputs to return

        Returns
        -------
        :
            One output per input, in the same order as `erf`
        """
        experiments = [
            SCM4OPTExperiment(
                function="run_erf_driven",
                timeseries=get_input_timeseries(
                    inp,
                    "Effective Radiative Forcing",
                    "W/m^2",
                    callable_name=type(self).__name__,
                ),
                kwargs={},
                experiment_levels=get_experiment_levels(inp),
            )
            for inp in erf
        ]
        return run_experiments(
            experiments,
            output_specs,
            supported=ERF_OUTPUT_VARIABLES,
            configuration=self.configuration,
        )
