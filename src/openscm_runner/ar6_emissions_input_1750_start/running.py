"""
Adapter protocol and run function for runs driven by AR6-style emissions from 1750
"""

from __future__ import annotations

from typing import Protocol

from openscm_runner.output import OpenSCMRunnerOutput, RunResults
from openscm_runner.output_specs import OutputCapabilities, OutputSpecs
from openscm_runner.running import run_adapters

from .inputs import AR6EmissionsInput1750Start, verify_ar6_emissions_input_1750_start


class AdapterAR6EmissionsInput1750Start(OutputCapabilities, Protocol):
    """
    Adapter that can run AR6-style emissions from 1750

    The input is emissions of the AR6 scenario species
    from 1750 (history and scenario joined), nothing else.
    This is not a CMIP experiment:
    the model starts in its 1750 (pre-industrial) state
    as it was set up for AR6 (i.e. a CMIP6-era starting point, not CMIP7)
    and is driven by the input emissions from 1750.

    The adapter is responsible for:

    - starting from its AR6 (CMIP6-era) 1750 state
    - being driven by the input's emissions for the whole run
      (i.e. not switching from concentrations to emissions part way through,
      as AR6-style scenario runs do)
    - applying its own natural (solar and volcanic) forcing,
      in line with its AR6 (CMIP6-era) setup
      (natural forcing isn't part of the input)

    Forcing: all (anthropogenic and natural).
    """

    def __call__(
        self,
        ar6_emissions: tuple[AR6EmissionsInput1750Start, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """
        Run the experiments

        Adapters don't have to verify the inputs (the `run_*` function does).

        Parameters
        ----------
        ar6_emissions
            Inputs to run (each element is exactly one experiment)

        output_specs
            Outputs to return

        Returns
        -------
        :
            One output per input, in the same order as `ar6_emissions`
        """


def run_ar6_emissions_input_1750_start(
    ar6_emissions: tuple[AR6EmissionsInput1750Start, ...],
    *,
    adapters: tuple[AdapterAR6EmissionsInput1750Start, ...],
    output_specs: OutputSpecs,
    run_checks: bool = True,
) -> RunResults[AdapterAR6EmissionsInput1750Start]:
    """
    Run AR6-style emissions from 1750 with each adapter

    This is the interface we recommend:
    calling adapters directly is for experts
    (adapters don't have to verify their inputs).

    Parameters
    ----------
    ar6_emissions
        Inputs to run (each element is exactly one experiment)

    adapters
        Adapters to run the experiments with

    output_specs
        Outputs to return.
        If `run_checks`, an adapter which doesn't support them all isn't called
        (the error is recorded in its result).

    run_checks
        Whether to verify the inputs and check each adapter's output support.
        Only turn this off if you know what you are doing.
        The checks of the returned outputs (count and type) are always done
        and adapters may still do their own checks.

    Returns
    -------
    :
        Result for each adapter, in the same order as `adapters`
    """
    if run_checks:
        verify_ar6_emissions_input_1750_start(ar6_emissions)

    return run_adapters(
        adapters,
        inputs=ar6_emissions,
        call=lambda adapter, inputs, output_specs: adapter(
            ar6_emissions=inputs, output_specs=output_specs
        ),
        output_specs=output_specs,
        run_checks=run_checks,
    )
