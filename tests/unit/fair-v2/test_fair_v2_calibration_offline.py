"""
Unit tests of the FaIR v2 calibrations (no network)
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from openscm_runner.adapters.fair_v2.calibration import (
    FAIR_CALIBRATE_V1_5_0,
    ZENODO_FILE_URL,
    FaIRV2Calibration,
    FaIRV2CalibrationDownloadError,
    check_calibration,
    download_calibration,
    get_calibration_file,
    load_parameters,
    load_prescribed_forcing,
)

pooch = pytest.importorskip("pooch")
requests = pytest.importorskip("requests")

# These are the FaIR v2 adapters' tests (see docs/development/testing.md)
pytestmark = pytest.mark.fair_v2


def test_v1_5_0_record_is_consistent() -> None:
    # Construction already checks the files and hashes agree
    assert FAIR_CALIBRATE_V1_5_0.n_members == 841
    assert set(FAIR_CALIBRATE_V1_5_0.prescribed_forcing_files) == {"Solar", "Volcanic"}


def test_hashes_must_match_the_files() -> None:
    with pytest.raises(ValueError, match=re.escape("Missing: ['species_configs")):
        dataclasses.replace(
            FAIR_CALIBRATE_V1_5_0,
            md5={
                k: v
                for k, v in FAIR_CALIBRATE_V1_5_0.md5.items()
                if k != FAIR_CALIBRATE_V1_5_0.species_configs_file
            },
        )

    with pytest.raises(ValueError, match=re.escape("Not used: ['extra.csv']")):
        dataclasses.replace(
            FAIR_CALIBRATE_V1_5_0,
            md5={**FAIR_CALIBRATE_V1_5_0.md5, "extra.csv": "0"},
        )


def test_get_calibration_file(fake_calibration: tuple[FaIRV2Calibration, Path]) -> None:
    calibration, directory = fake_calibration

    assert (
        get_calibration_file(calibration, directory, "solar.csv")
        == directory / "solar.csv"
    )


def test_get_calibration_file_unknown(
    fake_calibration: tuple[FaIRV2Calibration, Path],
) -> None:
    calibration, directory = fake_calibration

    with pytest.raises(ValueError, match="isn't one of the files"):
        get_calibration_file(calibration, directory, "other.csv")


def test_get_calibration_file_missing(
    fake_calibration: tuple[FaIRV2Calibration, Path],
) -> None:
    calibration, directory = fake_calibration
    (directory / "solar.csv").unlink()

    with pytest.raises(ValueError, match="doesn't exist"):
        get_calibration_file(calibration, directory, "solar.csv")

    with pytest.raises(ValueError, match="doesn't exist"):
        check_calibration(calibration, directory)


def test_get_calibration_file_changed(
    fake_calibration: tuple[FaIRV2Calibration, Path],
) -> None:
    calibration, directory = fake_calibration
    check_calibration(calibration, directory)

    with open(directory / "solar.csv", "a") as fh:
        fh.write("1753,0.3\n")

    with pytest.raises(ValueError, match="its md5 is"):
        check_calibration(calibration, directory)

    # Every loader checks the files it reads
    with pytest.raises(ValueError, match="its md5 is"):
        load_prescribed_forcing(calibration, directory)


def test_load_parameters(fake_calibration: tuple[FaIRV2Calibration, Path]) -> None:
    calibration, directory = fake_calibration

    parameters = load_parameters(calibration, directory)

    assert parameters.index.tolist() == [10, 20, 30]
    assert parameters["forcing_scale[Volcanic]"].tolist() == [1.0, 2.0, 0.5]


def test_load_prescribed_forcing(
    fake_calibration: tuple[FaIRV2Calibration, Path],
) -> None:
    calibration, directory = fake_calibration

    forcing = load_prescribed_forcing(calibration, directory)

    assert set(forcing) == {"Solar", "Volcanic"}
    pd.testing.assert_series_equal(
        forcing["Solar"],
        pd.Series([0.0, 0.1, 0.2], index=pd.Index([1750, 1751, 1752], name="year")),
        check_names=False,
    )


def test_load_prescribed_forcing_species_mismatch(
    fake_calibration: tuple[FaIRV2Calibration, Path],
) -> None:
    calibration, directory = fake_calibration
    wrong = dataclasses.replace(
        calibration,
        prescribed_forcing_files={"Sun": "solar.csv", "Volcanic": "volcanic.csv"},
    )

    with pytest.raises(ValueError, match="prescribes forcing for"):
        load_prescribed_forcing(wrong, directory)


def test_load_prescribed_forcing_more_than_one_timeseries(
    fake_calibration: tuple[FaIRV2Calibration, Path],
) -> None:
    calibration, directory = fake_calibration
    (directory / "solar.csv").write_text("year,a,b\n1750,0.0,0.0\n")
    changed = dataclasses.replace(
        calibration,
        md5={
            **calibration.md5,
            "solar.csv": pooch.file_hash(str(directory / "solar.csv"), alg="md5"),
        },
    )

    with pytest.raises(ValueError, match="Expected a single timeseries"):
        load_prescribed_forcing(changed, directory)


class FakeFetcher:
    """Stands in for what `pooch.create` returns"""

    def __init__(self, fetch: Any) -> None:
        self.fetch = fetch


def test_download_calibration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    created: dict[str, Any] = {}
    fetched: list[str] = []

    def create(**kwargs: Any) -> FakeFetcher:
        created.update(kwargs)
        return FakeFetcher(lambda name, **_: fetched.append(name))

    monkeypatch.setattr(pooch, "create", create)
    monkeypatch.setattr(pooch, "os_cache", lambda name: tmp_path / name)

    directory = download_calibration(FAIR_CALIBRATE_V1_5_0)

    assert (
        directory == tmp_path / "openscm-runner" / "fair-v2" / "fair-calibrate-v1.5.0"
    )
    assert created["path"] == directory
    assert fetched == list(FAIR_CALIBRATE_V1_5_0.md5)
    assert created["registry"] == {
        name: f"md5:{md5}" for name, md5 in FAIR_CALIBRATE_V1_5_0.md5.items()
    }
    assert created["urls"]["solar_forcing_timebounds.csv"] == ZENODO_FILE_URL.format(
        record="17392386", name="solar_forcing_timebounds.csv"
    )
    # Zenodo sometimes fails, so we retry
    assert created["retry_if_failed"] > 0


def test_download_calibration_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(name: str, **kwargs: Any) -> None:
        raise requests.ConnectionError("no network")  # noqa: TRY003

    monkeypatch.setattr(pooch, "create", lambda **kwargs: FakeFetcher(fail))

    with pytest.raises(
        FaIRV2CalibrationDownloadError, match="from Zenodo record 17392386 failed"
    ) as excinfo:
        download_calibration(FAIR_CALIBRATE_V1_5_0, cache_dir=tmp_path)

    # Nothing secret in the URL, so the cause is kept
    assert isinstance(excinfo.value.__cause__, requests.ConnectionError)
