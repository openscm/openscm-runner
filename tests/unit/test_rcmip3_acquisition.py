"""Offline tests for shared RCMIP phase 3 input acquisition."""

from __future__ import annotations

import hashlib
import importlib.util
import io
from pathlib import Path
import zipfile

import pytest

SCRIPT = Path(__file__).parents[1] / "test-data" / "rcmip3" / "acquire.py"
SPEC = importlib.util.spec_from_file_location("acquire_rcmip3_inputs", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
acquisition = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acquisition)


@pytest.fixture
def bundle(monkeypatch):
    buffer = io.BytesIO()
    members = {}
    with zipfile.ZipFile(buffer, "w") as archive:
        for key in ("emissions", "concentrations", "forcing"):
            member = f"input/{key}.csv"
            data = f"{key}\n".encode()
            archive.writestr(member, data)
            members[key] = (member, hashlib.sha256(data).hexdigest())
    data = buffer.getvalue()
    monkeypatch.setattr(acquisition, "MEMBERS", members)
    monkeypatch.setattr(acquisition, "ARCHIVE_SHA256", hashlib.sha256(data).hexdigest())
    calls = []

    def download(url, timeout):
        calls.append((url, timeout))
        return io.BytesIO(data)

    monkeypatch.setattr(acquisition, "urlopen", download)
    return members, calls


def test_acquire_rcmip3_downloads_and_reuses_verified_members(bundle, tmp_path):
    members, calls = bundle

    result = acquisition.acquire_rcmip3(tmp_path)

    assert result == {
        key: tmp_path / Path(member).name for key, (member, _) in members.items()
    }
    assert {key: path.read_text() for key, path in result.items()} == {
        "emissions": "emissions\n",
        "concentrations": "concentrations\n",
        "forcing": "forcing\n",
    }
    assert calls == [(acquisition.ARCHIVE_URL, 60)]
    assert acquisition.acquire_rcmip3(tmp_path) == result
    assert len(calls) == 1


@pytest.mark.parametrize("damage", ["archive", "member", "missing"])
def test_acquire_rcmip3_rejects_bad_download(bundle, monkeypatch, tmp_path, damage):
    members, _ = bundle
    if damage == "archive":
        monkeypatch.setattr(acquisition, "ARCHIVE_SHA256", "0" * 64)
    elif damage == "member":
        members["forcing"] = (members["forcing"][0], "0" * 64)
    else:
        members["forcing"] = ("input/missing.csv", members["forcing"][1])

    error = KeyError if damage == "missing" else ValueError
    with pytest.raises(error):
        acquisition.acquire_rcmip3(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_acquire_rcmip3_rejects_changed_cache(bundle, tmp_path):
    paths = acquisition.acquire_rcmip3(tmp_path)
    paths["emissions"].write_bytes(b"changed")

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        acquisition.acquire_rcmip3(tmp_path)
    assert paths["emissions"].read_bytes() == b"changed"


def test_acquire_scenariomip_verifies_download_and_cache(monkeypatch, tmp_path):
    data = b"Scenario,2023\nscen7-H,1.0\n"
    monkeypatch.setattr(
        acquisition, "SCENARIOMIP_SHA256", hashlib.sha256(data).hexdigest()
    )
    calls = []

    def download(url, timeout):
        calls.append((url, timeout))
        return io.BytesIO(data)

    monkeypatch.setattr(acquisition, "urlopen", download)
    path = acquisition.acquire_scenariomip_concentrations(tmp_path)

    assert path.read_bytes() == data
    assert calls == [(acquisition.SCENARIOMIP_URL, 60)]
    assert acquisition.acquire_scenariomip_concentrations(tmp_path) == path
    assert len(calls) == 1


@pytest.mark.parametrize("damage", ["download", "cache"])
def test_acquire_scenariomip_rejects_hash_mismatch(monkeypatch, tmp_path, damage):
    monkeypatch.setattr(acquisition, "SCENARIOMIP_SHA256", "0" * 64)
    path = tmp_path / acquisition.SCENARIOMIP_NAME
    if damage == "cache":
        path.write_bytes(b"changed")
    else:
        monkeypatch.setattr(
            acquisition, "urlopen", lambda url, timeout: io.BytesIO(b"changed")
        )

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        acquisition.acquire_scenariomip_concentrations(tmp_path)
    if damage == "download":
        assert not path.exists()
