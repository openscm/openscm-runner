"""Offline tests for the acceptance calibration acquisition."""

from __future__ import annotations

import hashlib
import importlib.util
import io
from pathlib import Path
import zipfile

import pytest

pytestmark = pytest.mark.ciceroscm

CALIBRATION = (
    Path(__file__).parents[2] / "acceptance" / "ciceroscm-ar7" / "calibration.py"
)
SPEC = importlib.util.spec_from_file_location(
    "cicero_acceptance_calibration", CALIBRATION
)
assert SPEC is not None and SPEC.loader is not None
calibration = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(calibration)


@pytest.fixture
def archive(monkeypatch):
    posterior = b'[{"Index": "member-1"}]'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive_file:
        archive_file.writestr(calibration.POSTERIOR_MEMBER, posterior)
    data = buffer.getvalue()
    monkeypatch.setattr(calibration, "ARCHIVE_SHA256", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(
        calibration, "POSTERIOR_SHA256", hashlib.sha256(posterior).hexdigest()
    )
    monkeypatch.setattr(
        calibration, "urlopen", lambda url, timeout: io.BytesIO(data)
    )
    return posterior


def test_acquire_posterior_downloads_and_reuses_verified_cache(
    archive, monkeypatch, tmp_path
):
    destination = calibration.acquire_posterior(tmp_path)
    assert destination.read_bytes() == archive

    def unexpected_download(*args, **kwargs):
        raise AssertionError("A verified cached posterior should be reused")

    monkeypatch.setattr(calibration, "urlopen", unexpected_download)
    assert calibration.acquire_posterior(tmp_path) == destination


@pytest.mark.parametrize("damage", ["archive", "posterior"])
def test_acquire_posterior_rejects_bad_download(archive, monkeypatch, tmp_path, damage):
    name = "ARCHIVE_SHA256" if damage == "archive" else "POSTERIOR_SHA256"
    monkeypatch.setattr(calibration, name, "0" * 64)

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        calibration.acquire_posterior(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_acquire_posterior_rejects_changed_cache(archive, tmp_path):
    destination = tmp_path / calibration.POSTERIOR_NAME
    destination.write_bytes(b"changed")

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        calibration.acquire_posterior(tmp_path)
    assert destination.read_bytes() == b"changed"


def test_acquire_posterior_rejects_missing_member(archive, monkeypatch, tmp_path):
    monkeypatch.setattr(calibration, "POSTERIOR_MEMBER", "missing.json")

    with pytest.raises(KeyError, match="missing.json"):
        calibration.acquire_posterior(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_acquire_gaspam_downloads_verified_table(monkeypatch, tmp_path):
    table = b"GAS\tEM_UNIT\nSO2\tTg_SO2\n"
    monkeypatch.setattr(calibration, "GASPAM_SHA256", hashlib.sha256(table).hexdigest())
    old_table = tmp_path / "gases_vupdate_2024_WMO_added_new.txt"
    old_table.write_bytes(b"old table")
    calls = []

    def download(url, timeout):
        calls.append((url, timeout))
        return io.BytesIO(table)

    monkeypatch.setattr(calibration, "urlopen", download)
    path = calibration.acquire_gaspam(tmp_path)

    assert path.read_bytes() == table
    assert calls == [(calibration.GASPAM_URL, 60)]
    assert calibration.acquire_gaspam(tmp_path) == path
    assert len(calls) == 1
    assert old_table.read_bytes() == b"old table"


def test_acquire_gaspam_rejects_bad_download(monkeypatch, tmp_path):
    monkeypatch.setattr(
        calibration, "urlopen", lambda _url, **_kwargs: io.BytesIO(b"wrong table")
    )

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        calibration.acquire_gaspam(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_acquire_gaspam_rejects_changed_cache(tmp_path):
    path = tmp_path / calibration.GASPAM_NAME
    path.write_bytes(b"changed")

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        calibration.acquire_gaspam(tmp_path)
    assert path.read_bytes() == b"changed"
