"""
Pieces shared by the SCM4OPT adapters
"""

from __future__ import annotations

import hashlib
import multiprocessing
from collections.abc import Mapping, Sequence
from concurrent.futures import Executor, Future, ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from openscm_runner.optional_dependencies import import_optional_dependency
from openscm_runner.output import EnsembleMemberResult, OpenSCMRunnerOutput
from openscm_runner.output_specs import OutputSpecs

from .naming import from_scm4opt_output, to_scm4opt_names

SCM4OPT_REQUIREMENT = "scm4opt"
"""Package that provides SCM4OPT (its in-memory interface is `scm4opt.api`)"""

CALIBRATION = "rcmip3-constrained-500"
"""
Calibration (ensemble) the adapters run

The 500-member ensemble of SCM4OPT(PY)v4.0's RCMIP phase 3 submission (v5.0.2):
constrained on the six RCMIP phase 3 targets and the AR6 ECS range,
members with ECS above 5.5 K excluded.
Each member's model options (in the member list) include its forcing formulas,
e.g. Etminan et al. (2016) or the logarithmic CO2 forcing.
"""

MEMBER_LIST_SHA256 = "f22dd54390aeab54659cf46047e3a69e493226fe9d53fab4a86c4a62d10772ed"
"""SHA-256 of the calibration's member list"""

MEMBER_LIST = Path("ensemble") / "rcmip_unc.txt"
"""Member list, relative to the scm4opt package's data directory"""

RESOURCE_SHA256: Mapping[str, str] = {
    # The calibration
    MEMBER_LIST.as_posix(): MEMBER_LIST_SHA256,
    # Pre-industrial control inputs of the experiments branching off pre-industrial
    "RCMIP3/piControl.csv": (
        "c676a7490f81df1b4e0f229dc7e3a7c3bcf2ae85e4bc147cf68a74bd9dfd00c4"
    ),
    "RCMIP3/piControl_conc.csv": (
        "4a276a74fd70ab24428479795ed50778fc18bd382ea2293bccb116927c95ddc1"
    ),
    "RCMIP3/esm-piControl.csv": (
        "fb39d470fe45d139804e98283b2d9a18dff9670fbc021eacb9134e97979e7cda"
    ),
    "RCMIP3/esm-piControl_conc.csv": (
        "4a276a74fd70ab24428479795ed50778fc18bd382ea2293bccb116927c95ddc1"
    ),
}
"""
Files the adapters need (relative to the scm4opt package's data directory)
and their SHA-256
"""


class SCM4OPTResourceError(ValueError):
    """Raised when a resource (calibration, input data) isn't the expected one"""


def import_scm4opt_api(callable_name: str) -> Any:
    """
    Import SCM4OPT's in-memory interface (`scm4opt.api`)

    Parameters
    ----------
    callable_name
        Name of the callable that needs it (used in the error message)

    Returns
    -------
    :
        The `scm4opt.api` module
    """
    return import_optional_dependency(
        "scm4opt.api",
        requirement=SCM4OPT_REQUIREMENT,
        callable_name=callable_name,
        extra="scm4opt-v4",
    )


def sha256(path: Path) -> str:
    """
    Get the SHA-256 of a file

    Parameters
    ----------
    path
        File

    Returns
    -------
    :
        Hex digest
    """
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@dataclass(frozen=True, kw_only=True)
class SCM4OPTAdapterConfiguration:
    """
    Configuration for the SCM4OPT adapters

    Every SCM4OPT adapter takes one of these.
    The same configuration can be used for all of them.
    It only sets how the runs are done, not the science:
    the adapters always run the calibration [CALIBRATION][(m).]
    with the data shipped with the scm4opt package.

    SCM4OPT runs in the calling process (or in worker processes),
    in memory: it reads only its own data files and writes nothing.
    """

    n_workers: int = 1
    """
    Number of processes to run ensemble members in at once

    With `n_workers=1` (and no `executor`),
    everything runs in the calling process,
    e.g. so you can do your own parallelisation around the adapters.
    """

    executor: Executor | None = None
    """
    Executor to run the ensemble members with, e.g. a pool you manage yourself

    If given, every ensemble member of every input is submitted to it as a task
    and we don't shut it down (its lifetime is yours to manage).
    If `None`, we run in the calling process if `n_workers` is one,
    otherwise in a pool of `n_workers` processes (spawn start method)
    which we make (and shut down) for each call.
    """

    testing_only_n_members: int | None = None
    """
    Only run the first this many members of the ensemble (for testing only)

    The members that are run keep their IDs,
    so the result is exactly a subset of a full run.

    /// warning | Use with caution
    If you set this, the outputs are not the calibrated distribution:
    don't use them for anything other than testing.
    ///
    """

    def __post_init__(self) -> None:  # noqa: D105
        if self.n_workers < 1:
            msg = f"n_workers must be at least 1, received {self.n_workers}"
            raise ValueError(msg)

    def load_members(self) -> tuple[Any, ...]:
        """
        Load the ensemble members to run, after checking the resources' hashes

        Returns
        -------
        :
            Ensemble members (`scm4opt.api.Member`)

        Raises
        ------
        SCM4OPTResourceError
            The member list or an input file isn't the expected one
        """
        api = import_scm4opt_api("SCM4OPTAdapterConfiguration.load_members")
        data_dir = package_data_dir()
        for rel, expected in RESOURCE_SHA256.items():
            check_sha256(data_dir / rel, expected)

        members = api.load_members(data_dir / MEMBER_LIST)
        if self.testing_only_n_members is not None:
            members = members[: self.testing_only_n_members]

        return tuple(members)


def package_data_dir() -> Path:
    """
    Get the scm4opt package's data directory

    Returns
    -------
    :
        Data directory
    """
    config = import_optional_dependency(
        "scm4opt.core.config",
        requirement=SCM4OPT_REQUIREMENT,
        callable_name="package_data_dir",
        extra="scm4opt-v4",
    )
    return Path(config.PACKAGE_DATA_DIR)


def check_sha256(path: Path, expected: str) -> None:
    """
    Check a file's SHA-256

    Parameters
    ----------
    path
        File

    expected
        Expected hex digest

    Raises
    ------
    SCM4OPTResourceError
        The file is missing or its hash isn't the expected one
    """
    if not Path(path).is_file():
        msg = f"{path} doesn't exist"
        raise SCM4OPTResourceError(msg)

    received = sha256(path)
    if received != expected:
        msg = f"{path} has SHA-256 {received}, expected {expected}"
        raise SCM4OPTResourceError(msg)


@dataclass(frozen=True, kw_only=True)
class SCM4OPTExperiment:
    """One experiment for an SCM4OPT adapter to run"""

    function: str
    """Function of `scm4opt.api` that runs one ensemble member"""

    inputs: pd.DataFrame
    """
    Input timeseries, in the units `function` takes

    `variable`, `region` and `unit` index levels, years as columns
    """

    experiment_levels: Mapping[str, Any]
    """Index levels (and their values) that identify the experiment"""


def run_member(
    function: str, inputs: pd.DataFrame, member: Any, kwargs: Mapping[str, Any]
) -> pd.DataFrame:
    """
    Run one ensemble member (a task, so it can run in a worker process)

    Parameters
    ----------
    function
        Function of `scm4opt.api` to run

    inputs
        Input timeseries

    member
        Ensemble member (`scm4opt.api.Member`)

    kwargs
        Keyword arguments of `function`

    Returns
    -------
    :
        Outputs (SCM4OPT's names)
    """
    api = import_scm4opt_api("run_member")
    out: pd.DataFrame = getattr(api, function)(inputs, member, **kwargs)
    return out


def run_experiments(
    experiments: Sequence[SCM4OPTExperiment],
    output_specs: OutputSpecs,
    *,
    supported: Mapping[str, str],
    configuration: SCM4OPTAdapterConfiguration,
) -> tuple[OpenSCMRunnerOutput, ...]:
    """
    Run SCM4OPT for every ensemble member of every experiment and convert the results

    Parameters
    ----------
    experiments
        Experiments to run

    output_specs
        Outputs to return

    supported
        Outputs the adapter supports: our name to SCM4OPT's name

    configuration
        Configuration to run with

    Returns
    -------
    :
        One output per experiment, in order, with the members in ensemble order
    """
    members = configuration.load_members()
    data_dir = package_data_dir()
    requested = output_specs.output_variables
    scm4opt_names = to_scm4opt_names(requested, supported)
    tasks = [
        (
            experiment.function,
            experiment.inputs,
            member,
            {"dat_dir": data_dir, "variables": scm4opt_names},
        )
        for experiment in experiments
        for member in members
    ]
    results = _run_tasks(tasks, configuration=configuration)

    outputs = []
    for i, experiment in enumerate(experiments):
        member_results = []
        for j, member in enumerate(members):
            result = results[i * len(members) + j]
            if isinstance(result, Exception):
                member_results.append(
                    EnsembleMemberResult.from_failure(member.id, result)
                )
                continue

            data = from_scm4opt_output(
                result,
                requested=requested,
                supported=supported,
                experiment_levels=experiment.experiment_levels,
            )
            member_results.append(EnsembleMemberResult.from_success(member.id, data))

        outputs.append(OpenSCMRunnerOutput(members=tuple(member_results)))

    return tuple(outputs)


def _run_tasks(
    tasks: Sequence[tuple[str, pd.DataFrame, Any, Mapping[str, Any]]],
    *,
    configuration: SCM4OPTAdapterConfiguration,
) -> list[pd.DataFrame | Exception]:
    """Run the tasks, keeping their order; a failed task gives its exception"""
    if configuration.executor is None and configuration.n_workers == 1:
        results: list[pd.DataFrame | Exception] = []
        for task in tasks:
            try:
                results.append(run_member(*task))
            except Exception as exc:
                results.append(exc)

        return results

    if configuration.executor is not None:
        executor = configuration.executor
        return _collect(
            [executor.submit(run_member, f, ts, m, kw) for f, ts, m, kw in tasks]
        )

    with ProcessPoolExecutor(
        max_workers=configuration.n_workers,
        mp_context=multiprocessing.get_context("spawn"),
    ) as pool:
        return _collect(
            [pool.submit(run_member, f, ts, m, kw) for f, ts, m, kw in tasks]
        )


def _collect(futures: Sequence[Future[pd.DataFrame]]) -> list[pd.DataFrame | Exception]:
    results: list[pd.DataFrame | Exception] = []
    for future in futures:
        try:
            results.append(future.result())
        except Exception as exc:
            results.append(exc)

    return results
