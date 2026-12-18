"""
The fair-calibrate calibrations the FaIR v2 adapters can run

A calibration is a set of files published on Zenodo:
the calibrated, constrained parameters (one row per ensemble member),
the species configuration, the prescribed forcing and the historical emissions.
The md5 of every file we use (as Zenodo publishes it) is recorded here
and checked whenever a file is read,
so the adapters only ever run exactly the published files.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from openscm_runner.optional_dependencies import import_optional_dependency

ZENODO_FILE_URL = "https://zenodo.org/api/records/{record}/files/{name}/content"
"""URL of a single file in a Zenodo record"""

DOWNLOAD_RETRIES = 3
"""
Number of times a failed download is retried

Zenodo sometimes answers with a server error (HTTP 500).
"""


class FaIRV2CalibrationDownloadError(RuntimeError):
    """Raised when downloading a calibration from Zenodo fails"""


@dataclass(frozen=True, kw_only=True)
class FaIRV2Calibration:
    """
    A fair-calibrate release: where to get it and what it must contain

    Raises
    ------
    ValueError
        `md5` doesn't give a hash for exactly the files the calibration uses
    """

    version: str
    """fair-calibrate version, e.g. `"1.5.0"`"""

    zenodo_record: str
    """ID of the Zenodo record the files are published in"""

    n_members: int
    """Number of ensemble members (rows of the parameters file)"""

    parameters_file: str
    """Name of the calibrated, constrained parameters file (one row per member)"""

    species_configs_file: str
    """Name of the species configuration file"""

    prescribed_forcing_files: Mapping[str, str]
    """
    FaIR species name to the name of the file holding its forcing

    One entry for each species whose `input_mode` is `"forcing"`
    in the species configuration.
    """

    historical_emissions_file: str
    """Name of the historical emissions file"""

    md5: Mapping[str, str]
    """
    File name to its md5, for every file we use

    The hashes are those Zenodo publishes for the files.
    """

    def __post_init__(self) -> None:
        """Check that there is a hash for exactly the files we use"""
        files = {
            self.parameters_file,
            self.species_configs_file,
            self.historical_emissions_file,
            *self.prescribed_forcing_files.values(),
        }
        if files != set(self.md5):
            msg = (
                "`md5` must give a hash for exactly the calibration's files. "
                f"Missing: {sorted(files - set(self.md5))}. "
                f"Not used: {sorted(set(self.md5) - files)}"
            )
            raise ValueError(msg)


FAIR_CALIBRATE_V1_5_0 = FaIRV2Calibration(
    version="1.5.0",
    zenodo_record="17392386",
    n_members=841,
    parameters_file="calibrated_constrained_parameters.csv",
    species_configs_file="species_configs_properties.csv",
    prescribed_forcing_files={
        "Solar": "solar_forcing_timebounds.csv",
        "Volcanic": "volcanic_forcing_timebounds.csv",
    },
    historical_emissions_file="historical_emissions_1750-2023_cmip7.csv",
    md5={
        "calibrated_constrained_parameters.csv": ("41611d96828bb3f9f593e40a4dd2da4e"),
        "species_configs_properties.csv": ("1014ee75660f2094b755b4bea2a93877"),
        "solar_forcing_timebounds.csv": ("b25b1dd79bc027c1cad4389997edc5a7"),
        "volcanic_forcing_timebounds.csv": ("3cf4e9515032c1694873baf8f61b91c5"),
        "historical_emissions_1750-2023_cmip7.csv": (
            "26285c316c719d11e8da0175ee61a5be"
        ),
    },
)
"""
fair-calibrate v1.5.0

Smith, C., fair calibration data 1.5.0, CC-BY-4.0,
[doi:10.5281/zenodo.17392386](https://doi.org/10.5281/zenodo.17392386).
"""


def download_calibration(
    calibration: FaIRV2Calibration, *, cache_dir: Path | None = None
) -> Path:
    """
    Download a calibration's files from Zenodo

    Only the files the calibration uses are downloaded.
    Nothing is downloaded if a file is already in the cache
    (and its hash matches).

    Parameters
    ----------
    calibration
        Calibration to download

    cache_dir
        Directory to save the downloads in.
        If `None`, the operating system's cache directory for openscm-runner.

    Returns
    -------
    :
        Directory holding the calibration's files

    Raises
    ------
    FaIRV2CalibrationDownloadError
        The download failed

    ValueError
        A downloaded file's hash doesn't match
    """
    pooch = import_optional_dependency(
        "pooch",
        requirement="pooch",
        callable_name="download_calibration",
        extra="fair-v2",
    )
    requests = import_optional_dependency(
        "requests",
        requirement="requests",
        callable_name="download_calibration",
        extra="fair-v2",
    )

    if cache_dir is None:
        cache_dir = Path(pooch.os_cache("openscm-runner")) / "fair-v2"

    directory = Path(cache_dir) / f"fair-calibrate-v{calibration.version}"
    fetcher = pooch.create(
        path=directory,
        # Unused: every file has its own URL
        base_url="",
        registry={name: f"md5:{md5}" for name, md5 in calibration.md5.items()},
        urls={
            name: ZENODO_FILE_URL.format(record=calibration.zenodo_record, name=name)
            for name in calibration.md5
        },
        retry_if_failed=DOWNLOAD_RETRIES,
    )
    for name in calibration.md5:
        try:
            # Zenodo can be slow to respond
            fetcher.fetch(name, downloader=pooch.HTTPDownloader(timeout=60))
        except requests.RequestException as exc:
            msg = (
                f"Downloading {name} of fair-calibrate v{calibration.version} "
                f"from Zenodo record {calibration.zenodo_record} failed"
            )
            raise FaIRV2CalibrationDownloadError(msg) from exc

    return directory


def get_calibration_file(
    calibration: FaIRV2Calibration, directory: Path, name: str
) -> Path:
    """
    Get the path to one of a calibration's files, checking its hash

    Parameters
    ----------
    calibration
        Calibration the file belongs to

    directory
        Directory holding the calibration's files

    name
        Name of the file

    Returns
    -------
    :
        Path to the file

    Raises
    ------
    ValueError
        The file isn't one of the calibration's files,
        doesn't exist or its hash doesn't match
    """
    if name not in calibration.md5:
        msg = (
            f"{name} isn't one of the files of fair-calibrate v{calibration.version}: "
            f"{sorted(calibration.md5)}"
        )
        raise ValueError(msg)

    path = Path(directory) / name
    if not path.is_file():
        msg = f"{path} doesn't exist"
        raise ValueError(msg)

    md5 = hashlib.md5(path.read_bytes(), usedforsecurity=False).hexdigest()
    if md5 != calibration.md5[name]:
        msg = (
            f"{path} isn't the file of fair-calibrate v{calibration.version}: "
            f"its md5 is {md5}, expected {calibration.md5[name]}"
        )
        raise ValueError(msg)

    return path


def check_calibration(calibration: FaIRV2Calibration, directory: Path) -> None:
    """
    Check that a directory holds exactly the files of a calibration

    Parameters
    ----------
    calibration
        Calibration to check against

    directory
        Directory holding the calibration's files

    Raises
    ------
    ValueError
        A file doesn't exist or its hash doesn't match
    """
    for name in calibration.md5:
        get_calibration_file(calibration, directory, name)


def load_parameters(calibration: FaIRV2Calibration, directory: Path) -> pd.DataFrame:
    """
    Load the calibrated, constrained parameters

    Parameters
    ----------
    calibration
        Calibration to load

    directory
        Directory holding the calibration's files

    Returns
    -------
    :
        One row per ensemble member.
        The index is the member IDs as in the file,
        which FaIR needs to match its configs to the file's rows
        (`fair.FAIR.override_defaults`).
    """
    path = get_calibration_file(calibration, directory, calibration.parameters_file)
    parameters = pd.read_csv(path, index_col=0)
    if parameters.shape[0] != calibration.n_members:  # pragma: no cover
        # Should not happen given the hash check
        raise AssertionError(parameters.shape[0])

    return parameters


def load_prescribed_forcing(
    calibration: FaIRV2Calibration, directory: Path
) -> dict[str, pd.Series[float]]:
    """
    Load the forcing of each species the calibration prescribes

    Parameters
    ----------
    calibration
        Calibration to load

    directory
        Directory holding the calibration's files

    Returns
    -------
    :
        FaIR species name to its forcing, with FaIR's timebounds (years) as index.
        FaIR doesn't apply `forcing_scale` to prescribed forcing,
        so this is the forcing before each member's scaling.

    Raises
    ------
    ValueError
        The species the calibration prescribes aren't those in
        [prescribed_forcing_files][(m).FaIRV2Calibration.],
        or a forcing file holds more than one timeseries
    """
    species_configs = pd.read_csv(
        get_calibration_file(calibration, directory, calibration.species_configs_file),
        index_col=0,
    )
    prescribed = set(species_configs.index[species_configs["input_mode"] == "forcing"])
    if prescribed != set(calibration.prescribed_forcing_files):
        msg = (
            f"fair-calibrate v{calibration.version} prescribes forcing for "
            f"{sorted(prescribed)}, but its record has forcing files for "
            f"{sorted(calibration.prescribed_forcing_files)}"
        )
        raise ValueError(msg)

    out = {}
    for specie, name in calibration.prescribed_forcing_files.items():
        forcing = pd.read_csv(
            get_calibration_file(calibration, directory, name), index_col=0
        )
        if forcing.shape[1] != 1:
            msg = (
                f"Expected a single timeseries in {name}, found {list(forcing.columns)}"
            )
            raise ValueError(msg)

        out[specie] = forcing.iloc[:, 0]

    return out
