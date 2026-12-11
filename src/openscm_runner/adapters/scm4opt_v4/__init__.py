"""
Adapters for SCM4OPT(PY)

SCM4OPT is a reduced-complexity coupled climate model
(carbon cycle, atmospheric chemistry, radiative forcing
and the DOECLIM energy balance model), run here through its Python package
([scm4opt](https://github.com/SooClimate/SCM4OPT_PY), its in-memory interface
`scm4opt.api`), with its RCMIP phase 3 calibration (500 members).
Install it with the `scm4opt-v4` extra.

Implemented:

- ERF-driven experiments starting from equilibrium
- CO2-concentration-driven and CO2-emission-driven experiments
  branching off CMIP7 pre-industrial

Layers:

- `base`: the configuration (calibration, data directory, parallelisation)
  and running, shared by the adapters
- `erf`, `cmip_pre_industrial_branch`: the adapters
- `naming`: translating our names and units to and from SCM4OPT's

SCM4OPT's time step is 1/6 year.
Its outputs are annual means (temperatures, heat uptake, forcing, concentrations,
carbon pools) or, for the ocean heat content, the value at the start of the year.
"""

from .base import CALIBRATIONS, SCM4OPTAdapterConfiguration, SCM4OPTResourceError
from .cmip_pre_industrial_branch import (
    SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial,
    SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial,
)
from .erf import SCM4OPTAdapterERFDrivenFromEquilibrium

__all__ = [
    "CALIBRATIONS",
    "SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial",
    "SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial",
    "SCM4OPTAdapterConfiguration",
    "SCM4OPTAdapterERFDrivenFromEquilibrium",
    "SCM4OPTResourceError",
]
