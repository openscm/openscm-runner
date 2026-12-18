"""
Fixtures for the FaIR v2 adapters' unit tests
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from openscm_runner.adapters.fair_v2.calibration import FaIRV2Calibration

FAKE_FILES = {
    "parameters.csv": (
        ",forcing_scale[Solar],forcing_scale[Volcanic]\n"
        "10,1.0,1.0\n"
        "20,0.5,2.0\n"
        "30,1.5,0.5\n"
    ),
    "species.csv": (
        "name,type,input_mode\n"
        "CO2 FFI,co2 ffi,emissions\n"
        "Solar,solar,forcing\n"
        "Volcanic,volcanic,forcing\n"
    ),
    "solar.csv": "year,erf\n1750,0.0\n1751,0.1\n1752,0.2\n",
    "volcanic.csv": "year,erf\n1750,0.0\n1751,-0.1\n1752,-0.2\n",
    # Units deliberately not FaIR's, plus a species the calibration doesn't run
    "history.csv": (
        "model,variable,unit,scenario,region,1750,1751,1752\n"
        "dummy,CO2 FFI,Mt CO2/yr,historical,World,1000.0,2000.0,3000.0\n"
        "dummy,Halon-1202,kt Halon1202/yr,historical,World,0.0,0.0,0.0\n"
    ),
}
"""A tiny calibration: file name to contents"""


@pytest.fixture
def fake_calibration(tmp_path: Path) -> tuple[FaIRV2Calibration, Path]:
    """
    A tiny calibration and the directory holding its files

    The hashes are of the files as written, so every check passes.
    """
    for name, contents in FAKE_FILES.items():
        (tmp_path / name).write_text(contents)

    calibration = FaIRV2Calibration(
        version="0.0.0",
        zenodo_record="0",
        n_members=3,
        parameters_file="parameters.csv",
        species_configs_file="species.csv",
        prescribed_forcing_files={"Solar": "solar.csv", "Volcanic": "volcanic.csv"},
        historical_emissions_file="history.csv",
        md5={
            name: hashlib.md5(
                (tmp_path / name).read_bytes(), usedforsecurity=False
            ).hexdigest()
            for name in FAKE_FILES
        },
    )

    return calibration, tmp_path
