"""Acquire selected CICERO-SCM acceptance calibration resources."""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import tempfile
from urllib.request import urlopen
import zipfile

ARCHIVE_URL = (
    "https://zenodo.org/api/records/25104562/files/"
    "maritsandstad/ciceroscm-calibrated-configuration-sets-v2.0.0.zip/content"
)
ARCHIVE_SHA256 = "02e6495e5bd74090b95f9f61093bf0e0909a0684ca5ab00ad16ad8cc08b37309"
POSTERIOR_MEMBER = (
    "maritsandstad-ciceroscm-calibrated-configuration-sets-a7a3a43/"
    "calibrated_ensembles/metric_calibration_DEC_2026/"
    "draw_metric_reweighted_500.json"
)
POSTERIOR_SHA256 = "6db7a70fd60b109e8c0305547624bd7c0239353872676002c7cde2f2bbd8b6fa"
POSTERIOR_NAME = "draw_metric_reweighted_500.json"
GASPAM_URL = (
    "https://raw.githubusercontent.com/ciceroOslo/ciceroscm/"
    "de2a84e93f281b933d247dd0eb29e58527120a31/tests/test-data/"
    "gases_vupdate_2024_WMO_added_new.txt"
)
GASPAM_SHA256 = "53f248c361245089ee5c031e47d18b4f28ee54961612ef018132307673799548"
GASPAM_NAME = "ciceroscm-2.1.5-gases_vupdate_2024_WMO_added_new.txt"


def _verify_sha256(data: bytes, expected: str, description: str) -> None:
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise ValueError(
            f"{description} SHA-256 mismatch: expected {expected}, got {actual}"
        )


def _acquire_member(
    cache_dir: Path,
    *,
    name: str,
    url: str,
    archive_sha256: str,
    member: str,
    member_sha256: str,
) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / name
    if destination.exists():
        _verify_sha256(destination.read_bytes(), member_sha256, str(destination))
        return destination

    with urlopen(url, timeout=60) as response:
        archive_bytes = response.read()
    _verify_sha256(archive_bytes, archive_sha256, "CICERO calibration archive")
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        data = archive.read(member)
    _verify_sha256(data, member_sha256, f"CICERO archive member {member}")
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


def acquire_posterior(cache_dir: Path) -> Path:
    """Return the verified posterior, downloading it when absent."""
    return _acquire_member(
        cache_dir,
        name=POSTERIOR_NAME,
        url=ARCHIVE_URL,
        archive_sha256=ARCHIVE_SHA256,
        member=POSTERIOR_MEMBER,
        member_sha256=POSTERIOR_SHA256,
    )


def acquire_gaspam(cache_dir: Path) -> Path:
    """Return the verified gas table, downloading it when absent."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    destination = cache_dir / GASPAM_NAME
    if destination.exists():
        _verify_sha256(destination.read_bytes(), GASPAM_SHA256, str(destination))
        return destination
    with urlopen(GASPAM_URL, timeout=60) as response:
        data = response.read()
    _verify_sha256(data, GASPAM_SHA256, "CICERO gas table")
    _write_atomic(destination, data)
    return destination
