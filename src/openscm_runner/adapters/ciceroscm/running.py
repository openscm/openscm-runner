"""Native CICERO-SCM distribution execution."""

from __future__ import annotations

import re
from collections.abc import Callable
from copy import deepcopy
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from typing import Protocol, cast

import pandas as pd

from .resources import CiceroResources

NativeRunner = Callable[
    [
        CiceroResources,
        tuple[dict[str, object], ...],
        list[dict[str, object]],
        tuple[str, ...],
        int,
    ],
    pd.DataFrame,
]


class CiceroNotFoundError(ImportError):
    """Raised when the supported CICERO-SCM backend is unavailable"""


class _Distribution(Protocol):
    cfgs: list[dict[str, object]]

    def run_over_distribution(
        self,
        scendata: list[dict[str, object]],
        output_vars: list[str],
        max_workers: int,
    ) -> pd.DataFrame: ...


def check_native_version(expected: str | None = None) -> None:
    """
    Check the installed CICERO-SCM release and an optional expected version

    Parameters
    ----------
    expected
        Exact version required by the scientific configuration, if provided
    """
    try:
        installed = version("ciceroscm")
    except PackageNotFoundError as exc:
        msg = "The CICERO adapter requires ciceroscm; install openscm-runner[ciceroscm]"
        raise CiceroNotFoundError(msg) from exc
    release = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\.post\d+)?", installed)
    if release is None or tuple(map(int, release.groups())) < (2, 1, 3):
        msg = f"CICERO adapter requires a stable ciceroscm>=2.1.3; found {installed}"
        raise RuntimeError(msg)
    if expected is not None and installed != expected:
        msg = f"Expected ciceroscm {expected}, found {installed}"
        raise RuntimeError(msg)


def run_native(
    resources: CiceroResources,
    configurations: tuple[dict[str, object], ...],
    scenarios: list[dict[str, object]],
    variables: tuple[str, ...],
    workers: int,
) -> pd.DataFrame:
    """
    Run CICERO-SCM's distribution interface with explicit native inputs

    Parameters
    ----------
    resources
        CICERO input resources including the posterior

    configurations
        Selected posterior members in their intended order

    scenarios
        Prepared native scenario inputs

    variables
        Native output variable names

    workers
        Maximum native workers; one uses CICERO's serial path

    Returns
    -------
    :
        Native distribution output dataframe
    """
    check_native_version()
    try:
        module = import_module("ciceroscm.parallel.distributionrun")
    except ImportError as exc:
        msg = (
            "The installed ciceroscm package cannot provide the distribution runner; "
            "reinstall openscm-runner[ciceroscm]"
        )
        raise CiceroNotFoundError(msg) from exc
    distribution = cast(
        _Distribution,
        module.DistributionRun(None, json_file_name=str(resources.posterior)),
    )
    distribution.cfgs = list(deepcopy(configurations))
    result = distribution.run_over_distribution(
        scenarios, list(variables), max_workers=workers
    )
    if not isinstance(result, pd.DataFrame):
        msg = "CICERO DistributionRun must return a pandas DataFrame"
        raise TypeError(msg)
    return result