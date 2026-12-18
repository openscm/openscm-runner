"""
Adapters for FaIR v2 with a fair-calibrate calibration

These use FaIR v2.2.5 with a calibration from fair-calibrate,
e.g. [FAIR_CALIBRATE_V1_5_0][(p).] (841 ensemble members).
Both are public: FaIR is installed with the `fair-v2` extra
and the calibration's files are downloaded from Zenodo
([FaIRV2AdapterConfiguration.from_zenodo][(p).]),
or you can pass in a directory which already holds them.
Either way, every file's hash is checked before it is used.

There is no default calibration:
you choose one when you make the configuration.

The calibration's files are saved in pooch's cache directory
(see [download_calibration][(p).]), nothing else is written to disk.

Scientific choices (the same for every adapter):

- every run starts in 1750 from FaIR's pre-industrial state,
  so the adapters add the history and natural forcing the experiment needs
  (see each adapter)
- methane's lifetime uses FaIR's `thornhill2021` method,
  as the calibration was made with it
  (FaIR's default, `leach2021`, ignores the other species
  which the calibration's methane lifetime depends on)
- by default, the members run deterministically (no internal variability),
  as fair-calibrate's constrained runs do.
  FaIR's stochastic mode is opt-in
  ([FaIRV2AdapterConfiguration.stochastic_run][(p).]),
  with each member's seed from the calibration
- solar and volcanic forcing are the calibration's,
  scaled by each member's `forcing_scale`
- outputs are the values at the start of each year
  (FaIR's timebounds), not annual means (decision [B04][b04])

Implemented:

- AR7 scenarios

Layers:

- `base`: the configuration and running shared by the adapters
- `ar_scenarios`: the adapters
- `naming`: translating our names and units to and from FaIR's
- `running`: runs FaIR (serially or in parallel),
  knows nothing about experiments
- `calibration`: the calibrations and getting their files from Zenodo
"""

from .ar_scenarios import FaIRV2AdapterAR7Scenario
from .base import FaIRV2AdapterConfiguration, FaIRV2VersionError
from .calibration import (
    FAIR_CALIBRATE_V1_5_0,
    FaIRV2Calibration,
    FaIRV2CalibrationDownloadError,
    download_calibration,
)

__all__ = [
    "FAIR_CALIBRATE_V1_5_0",
    "FaIRV2AdapterAR7Scenario",
    "FaIRV2AdapterConfiguration",
    "FaIRV2Calibration",
    "FaIRV2CalibrationDownloadError",
    "FaIRV2VersionError",
    "download_calibration",
]
