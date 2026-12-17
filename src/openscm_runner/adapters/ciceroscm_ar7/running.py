"""Native CICERO-SCM distribution execution."""

from __future__ import annotations

import re
from concurrent.futures import Executor
from copy import deepcopy
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
from typing import Protocol, cast

import pandas as pd

from .resources import CiceroResources

class NativeRunner(Protocol):
    def __call__(
        self,
        resources: CiceroResources,
        configurations: tuple[dict[str, object], ...],
        scenarios: list[dict[str, object]],
        variables: tuple[str, ...],
        workers: int,
        executor: Executor | None = None,
    ) -> pd.DataFrame: ...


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


def _wrapper_tasks(
    configurations: tuple[dict[str, object], ...],
    scenarios: list[dict[str, object]],
    variables: tuple[str, ...],
    workers: int,
) -> list[tuple[dict[str, object], tuple[dict[str, object], ...], tuple[str, ...]]]:
    """Partition scenario/member work into serial CICERO wrapper tasks"""
    if workers <= 0:
        msg = "workers must be positive"
        raise ValueError(msg)
    if not scenarios or not configurations:
        return []

    total_runs = len(configurations) * len(scenarios)
    if len(scenarios) >= workers or total_runs < workers:
        partitions = [(scenario, configurations) for scenario in scenarios]
    else:
        batch_size = total_runs // workers
        partitions = [
            (scenario, configurations[start : start + batch_size])
            for scenario in scenarios
            for start in range(0, len(configurations), batch_size)
        ]

    return [
        (deepcopy(scenario), tuple(deepcopy(config_chunk)), variables)
        for scenario, config_chunk in partitions
    ]


def _run_wrapper_task(
    scenariodata: dict[str, object],
    configurations: tuple[dict[str, object], ...],
    variables: tuple[str, ...],
) -> pd.DataFrame:
    """Run one serial configuration chunk through CICERO's model wrapper"""
    defaults = {"nystart": 1750, "nyend": 2100, "emstart": 1850}
    for name, default in defaults.items():
        if not isinstance(scenariodata.get(name), (int, float)):
            scenariodata[name] = default

    module = import_module("ciceroscm.parallel.cscmparwrapper")
    wrapper = module.CSCMParWrapper(scenariodata)
    result = wrapper.run_over_cfgs(list(configurations), list(variables))
    if not isinstance(result, pd.DataFrame):
        msg = "CICERO CSCMParWrapper must return a pandas DataFrame"
        raise TypeError(msg)
    return result


def run_native(
    resources: CiceroResources,
    configurations: tuple[dict[str, object], ...],
    scenarios: list[dict[str, object]],
    variables: tuple[str, ...],
    workers: int,
    executor: Executor | None = None,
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
        Maximum native workers, or desired task partitions with an executor

    executor
        Caller-owned executor for serial CICERO wrapper tasks. If `None`, the
        native distribution runner manages its own workers.

    Returns
    -------
    :
        Native distribution output dataframe
    """
    check_native_version()
    module_name = (
        "ciceroscm.parallel.distributionrun"
        if executor is None
        else "ciceroscm.parallel.cscmparwrapper"
    )
    try:
        module = import_module(module_name)
    except ImportError as exc:
        runner_name = "distribution runner" if executor is None else "parallel wrapper"
        msg = (
            f"The installed ciceroscm package cannot provide the {runner_name}; "
            "reinstall openscm-runner[ciceroscm]"
        )
        raise CiceroNotFoundError(msg) from exc
    if executor is None:
        distribution = cast(
            _Distribution,
            module.DistributionRun(None, json_file_name=str(resources.posterior)),
        )
        distribution.cfgs = list(deepcopy(configurations))
        result = distribution.run_over_distribution(
            scenarios, list(variables), max_workers=workers
        )
    else:
        if not hasattr(module, "CSCMParWrapper"):
            msg = "The installed ciceroscm package cannot provide CSCMParWrapper"
            raise CiceroNotFoundError(msg)
        tasks = _wrapper_tasks(configurations, scenarios, variables, workers)
        if not tasks:
            return pd.DataFrame()
        futures = [executor.submit(_run_wrapper_task, *task) for task in tasks]
        result = pd.concat([future.result() for future in futures])
    if not isinstance(result, pd.DataFrame):
        msg = "CICERO DistributionRun must return a pandas DataFrame"
        raise TypeError(msg)
    return result