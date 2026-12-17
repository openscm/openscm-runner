"""
Adapters for FaIR v2.1.4 with calibration v1.2.0 (FACTS' setup)

FaIR's response depends on both the model version and the calibration,
so both are part of the name.
The calibration (https://zenodo.org/records/8399112, v1.2.0, 1001 members)
doesn't ship with this package, so you pass the locations of its files in
([FaIRFiles][(p).]).
Install FaIR with the `fair-v2-1-4-calibration-v1-2-0` extra
(`pip install 'openscm-runner[fair-v2-1-4-calibration-v1-2-0]'`).

Implemented:

- AR6-style emissions from 1750
  ([FaIRAdapterAR6EmissionsInput1750Start][(p).])

/// warning | Prototype
These haven't been through openscm-runner's acceptance testing.
///
"""

from .ar6_emissions_input_1750_start import (
    FaIRAdapterAR6EmissionsInput1750Start,
    FaIRFiles,
)

__all__ = ["FaIRAdapterAR6EmissionsInput1750Start", "FaIRFiles"]
