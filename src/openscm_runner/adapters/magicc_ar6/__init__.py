"""
Adapters for MAGICC as used in its AR6 probabilistic configuration

These all use MAGICC v7.5.3
with the AR6 probabilistic distribution (600 ensemble members).
Neither ships with this package, so you pass their locations in
(via [MAGICCAR6AdapterConfiguration][(p).], which every adapter takes)
or download them with a magicc.org token
([MAGICCAR6AdapterConfiguration.from_token][(p).]).
[MAGICCAR6AdapterConfiguration.from_environment][(p).] does either,
depending on which environment variables are set (it's what our tests use).
You can get the token (or download them yourself)
from https://magicc.org/download/magicc7 after logging in.

Implemented:

- AR6 scenarios, including anthropogenic-only and CO2-forcing-only versions
- AR6-style emissions from 1750 (emissions-driven for the whole run)
- ERF-driven experiments starting from equilibrium

/// note | We probably won't implement any more adapters for MAGICC AR6
Setting MAGICC v7.5.3 up for anything other than
the AR6 scenario runs it was built for is too annoying
(e.g. making it branch off CMIP pre-industrial, i.e. piControl,
takes a lot of setup).
So these are likely the only adapters there will be for MAGICC AR6.
In particular, there won't be an AR7 scenario adapter
([MAGICCAR6AdapterAR7Scenario][(p).] raises `NotImplementedError`).
The exception is runs starting in 1750
(that is how MAGICC v7.5.3 was set up to run,
so it is much easier than the CMIP-style runs):
[MAGICCAR6AdapterAR6EmissionsInput1750Start][(p).] does this.
///

/// warning | MAGICC is run in temporary directories
MAGICC reads its inputs from, and writes its outputs to, files,
so each piece of work is run in its own fresh temporary directory
(deleted once the run is done), not in the MAGICC installation.
These are made with [tempfile][] in its default location.
To put them somewhere else (e.g. if the default location is small or slow),
set the `TMPDIR` environment variable before starting Python.
///

Layers:

- `base`: the configuration and running shared by the adapters
- `ar_scenarios`, `ar6_emissions_input_1750_start`, `erf`: the adapters
- `naming`: translating our names and units to and from MAGICC's
- `running`: runs the MAGICC executable (serially or in parallel),
  knows nothing about experiments
- `io`: MAGICC's file formats
- `ensemble`: fixed inputs
  (the AR6 probabilistic distribution)
- `download`: getting MAGICC and the distribution from magicc.org
"""

from .ar6_emissions_input_1750_start import (
    MAGICCAR6AdapterAR6EmissionsInput1750Start,
)
from .ar_scenarios import (
    MAGICCAR6AdapterAR6Scenario,
    MAGICCAR6AdapterAR6ScenarioAnthropogenicOnly,
    MAGICCAR6AdapterAR6ScenarioCO2ForcingOnly,
    MAGICCAR6AdapterAR7Scenario,
)
from .base import (
    MAGICCAR6AdapterConfiguration,
    MAGICCAR6NotFoundError,
)
from .download import (
    MAGICCAR6AdapterPieces,
    MAGICCDownloadError,
    get_magicc_ar6_adapter_pieces,
)
from .erf import MAGICCAR6AdapterERFDrivenFromEquilibrium

__all__ = [
    "MAGICCAR6AdapterAR6EmissionsInput1750Start",
    "MAGICCAR6AdapterAR6Scenario",
    "MAGICCAR6AdapterAR6ScenarioAnthropogenicOnly",
    "MAGICCAR6AdapterAR6ScenarioCO2ForcingOnly",
    "MAGICCAR6AdapterAR7Scenario",
    "MAGICCAR6AdapterConfiguration",
    "MAGICCAR6AdapterERFDrivenFromEquilibrium",
    "MAGICCAR6AdapterPieces",
    "MAGICCAR6NotFoundError",
    "MAGICCDownloadError",
    "get_magicc_ar6_adapter_pieces",
]
