"""Acquire shared RCMIP phase 3 input files from the pinned protocol bundle."""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen
import zipfile

ARCHIVE_URL = (
    "https://zenodo.org/api/records/23347317/files/"
    "RCMIP3_protocol_bundle_V3_0_1.zip/content"
)
ARCHIVE_SHA256 = "03dc520c1a0636d3033bd7ca193474dce101e1d17c2d202a4db327d26b1532b4"
SCENARIOMIP_URL = (
    "https://gitlab.com/rcmip/rcmip-phase-3/-/raw/"
    "449e56d880d79c0ceca11530e0701c282204179b/ScenarioMIP/"
    "rcmip_phase3_concentrations_ScenarioMIP_v3.0.1.csv"
)
SCENARIOMIP_NAME = "rcmip_phase3_concentrations_ScenarioMIP_v3.0.1.csv"
SCENARIOMIP_SHA256 = (
    "ebdfb66f5b1191270cab27ee99de1695248a6a67c255eb544dc229d3bafdff97"
)
MEMBERS = {
    "emissions": (
        "RCMIP3_input_datafiles/rcmip_phase3_emissions_v3.0.1.csv",
        "6b32df00635b513a44242ca3a4a62457a93fb9ebfa9ebf2afb860882e75ade51",
    ),
    "concentrations": (
        "RCMIP3_input_datafiles/rcmip_phase3_concentrations_v3.0.1.csv",
        "1bc8876f87e2fe97caa37443ee3f0e1b2908d40a30ac7c84967a04f3ddb29634",
    ),
    "forcing": (
        "RCMIP3_input_datafiles/rcmip_phase3_forcing_v3.0.1.csv",
        "71cff486d1d8a1bb5b7274f4c5a9c7c9cf46ed707e5abf7023b999531256f4f2",
    ),
}


def acquire_rcmip3(cache_dir: Path) -> dict[str, Path]:
    """Return verified shared input files, downloading the bundle if needed."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    result = {
        key: cache_dir / Path(member).name
        for key, (member, _) in MEMBERS.items()
    }
    missing = {}
    for key, (member, expected) in MEMBERS.items():
        path = result[key]
        if path.exists():
            _verify_sha256(path.read_bytes(), expected, str(path))
        else:
            missing[key] = (member, expected)

    if not missing:
        return result

    with urlopen(ARCHIVE_URL, timeout=60) as response:
        archive_bytes = response.read()
    _verify_sha256(archive_bytes, ARCHIVE_SHA256, "RCMIP archive")
    pending = {}
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        for key, (member, expected) in missing.items():
            data = archive.read(member)
            _verify_sha256(data, expected, f"RCMIP member {member}")
            pending[key] = data
    for key, data in pending.items():
        _write_atomic(result[key], data)
    return result


def acquire_scenariomip_concentrations(cache_dir: Path) -> Path:
    """Return the verified RCMIP ScenarioMIP concentration input."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / SCENARIOMIP_NAME
    if destination.exists():
        _verify_sha256(destination.read_bytes(), SCENARIOMIP_SHA256, str(destination))
        return destination

    with urlopen(SCENARIOMIP_URL, timeout=60) as response:
        data = response.read()
    _verify_sha256(data, SCENARIOMIP_SHA256, "RCMIP ScenarioMIP concentrations")
    _write_atomic(destination, data)
    return destination


def _write_atomic(destination: Path, data: bytes) -> None:
    temporary = tempfile.NamedTemporaryFile(dir=destination.parent, delete=False)
    temporary_path = Path(temporary.name)
    try:
        with temporary:
            temporary.write(data)
        os.replace(temporary_path, destination)
    finally:
        temporary_path.unlink(missing_ok=True)


def _verify_sha256(data: bytes, expected: str, description: str) -> None:
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise ValueError(
            f"{description} SHA-256 mismatch: expected {expected}, got {actual}"
        )
