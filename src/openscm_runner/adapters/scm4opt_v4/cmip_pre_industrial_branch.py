"""
SCM4OPT adapters for CMIP experiments branching off pre-industrial

Implemented: the CO2-only experiments branching off CMIP7 pre-industrial.

The pre-industrial state is that of SCM4OPT's RCMIP phase 3 piControl
(concentration-driven) and esm-piControl (CO2 emission-driven) runs,
from the CMIP7 1850 values of RCMIP phase 3 (protocol v3.0.2).
Everything other than CO2 is held at it for the whole run:
non-CO2 concentrations and emissions, no natural forcing (solar and volcanic ERF zero)
and no land-use change.
The forcing is relative to this state.

This state is CMIP7's except for small differences,
which we keep so that the physics are those the ensemble was calibrated with:

- CO2 (284.29727 ppm) and N2O (271.57 ppb) are exactly CMIP7's.
  CH4 is CMIP7's for members with the Myhre et al. (1998) CH4 forcing (798.80 ppb),
  2.4 ppb lower for members with the Etminan et al. (2016) one (796.39 ppb).
  These experiments take no CH4 input: this is the state each member holds
  for the whole run. SCM4OPT's CH4 inputs are anomalies relative to one baseline,
  which each member adds to the reference concentration of its own CH4 forcing formula.
  The CH4 forcing is zero for both (it is relative to this state).
  So for the Etminan members this state is 2.4 ppb of CH4 below
  a setup with CMIP7's pre-industrial CH4 prescribed.
  We keep the per-member baselines because they are part of the tuned calibration;
  a future calibration (e.g. for an AR7 assessment) would use one CMIP7 baseline.
- CF4 is 0.01 ppt above SCM4OPT's reference (34.04 ppt),
  a constant forcing of 1e-6 W/m^2.
- Some forcing terms start slightly off this state:
  the stratospheric ozone forcing (its lagged N2O and halogen terms
  start from SCM4OPT's own 1850 state) settles within about ten years
  to an offset of up to 2.3e-3 W/m^2 (median 2e-5 W/m^2),
  and the tropospheric ozone forcing is -0.01 W/m^2 in the first 1/6-year step
  (gone within a year).

So with CO2 held at its pre-industrial value
(i.e. everything held at the RCMIP phase 3 1850 state),
the CO2 forcing is exactly zero but the temperature isn't exactly zero:
it stays within 2e-3 K (over 500 years, every member; 3e-4 K for the median member).
SCM4OPT's chemistry stays on, so CO2-driven warming still changes,
e.g., the tropospheric ozone forcing (see decisions B16 and B18).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from openscm_runner.cmip_pre_industrial_branch import (
    CMIP7PreIndustrialBranchCO2Concentrations,
    CMIP7PreIndustrialBranchCO2Emissions,
)
from openscm_runner.output import OpenSCMRunnerOutput
from openscm_runner.output_specs import OutputSpecs

from .base import SCM4OPTAdapterConfiguration, SCM4OPTExperiment, run_experiments
from .naming import (
    COUPLED_OUTPUT_VARIABLES,
    get_experiment_levels,
    get_inputs,
)


@dataclass(frozen=True, kw_only=True)
class SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial:
    """
    SCM4OPT adapter for CO2-concentration-driven experiments from CMIP7 pre-industrial

    For experiment details, see
    [AdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial][openscm_runner.cmip_pre_industrial_branch.running.].

    The CO2 concentrations are taken as SCM4OPT's RCMIP phase 3 inputs are:
    each year's value at the start of the year, linear in between.
    """

    supported_output_variables: ClassVar[frozenset[str]] = frozenset(
        COUPLED_OUTPUT_VARIABLES
    )
    """Output variables this adapter can provide"""

    configuration: SCM4OPTAdapterConfiguration
    """Configuration to run with"""

    def __call__(
        self,
        co2_concentrations: tuple[CMIP7PreIndustrialBranchCO2Concentrations, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """
        Run the experiments

        Adapters don't have to verify the inputs (the `run_*` function does).

        Parameters
        ----------
        co2_concentrations
            Inputs to run (each element is exactly one experiment)

        output_specs
            Outputs to return

        Returns
        -------
        :
            One output per input, in the same order as `co2_concentrations`
        """
        experiments = [
            SCM4OPTExperiment(
                function="run_co2_concentration_driven",
                inputs=get_inputs(
                    inp,
                    {"Atmospheric Concentrations|CO2": "ppm"},
                    callable_name=type(self).__name__,
                ),
                experiment_levels=get_experiment_levels(inp),
            )
            for inp in co2_concentrations
        ]
        return run_experiments(
            experiments,
            output_specs,
            supported=COUPLED_OUTPUT_VARIABLES,
            configuration=self.configuration,
        )


@dataclass(frozen=True, kw_only=True)
class SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial:
    """
    SCM4OPT adapter for CO2-emission-driven experiments from CMIP7 pre-industrial

    For experiment details, see
    [AdapterCO2EmissionDrivenFromCMIP7PreIndustrial][openscm_runner.cmip_pre_industrial_branch.running.].

    The fossil CO2 emissions are SCM4OPT's industrial CO2 emissions
    (there are no land-use CO2 emissions);
    each year's value is taken at the start of the year, linear in between,
    as in SCM4OPT's RCMIP phase 3 inputs.
    """

    supported_output_variables: ClassVar[frozenset[str]] = frozenset(
        COUPLED_OUTPUT_VARIABLES
    )
    """Output variables this adapter can provide"""

    configuration: SCM4OPTAdapterConfiguration
    """Configuration to run with"""

    def __call__(
        self,
        co2_emissions: tuple[CMIP7PreIndustrialBranchCO2Emissions, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """
        Run the experiments

        Adapters don't have to verify the inputs (the `run_*` function does).

        Parameters
        ----------
        co2_emissions
            Inputs to run (each element is exactly one experiment)

        output_specs
            Outputs to return

        Returns
        -------
        :
            One output per input, in the same order as `co2_emissions`
        """
        experiments = [
            SCM4OPTExperiment(
                function="run_co2_emission_driven",
                inputs=get_inputs(
                    inp,
                    {"Emissions|CO2|Fossil": "Mt CO2/yr"},
                    callable_name=type(self).__name__,
                ),
                experiment_levels=get_experiment_levels(inp),
            )
            for inp in co2_emissions
        ]
        return run_experiments(
            experiments,
            output_specs,
            supported=COUPLED_OUTPUT_VARIABLES,
            configuration=self.configuration,
        )
