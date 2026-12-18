"""
Pieces shared by the FaIR v2 adapters
"""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import Executor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from openscm_runner.optional_dependencies import import_optional_dependency
from openscm_runner.output import EnsembleMemberResult, OpenSCMRunnerOutput

from .calibration import (
    FaIRV2Calibration,
    check_calibration,
    download_calibration,
    get_calibration_file,
    load_parameters,
)
from .naming import convert_units
from .running import FaIRExperiment, FaIRTaskResult, run_fair

FAIR_VERSION = "2.2.5"
"""
FaIR version the adapters use

The calibrations are made for a specific FaIR version,
so we check the installed version rather than trusting the pin.
"""


class FaIRV2VersionError(RuntimeError):
    """Raised when the installed FaIR isn't the version the adapters use"""


def check_fair_version() -> None:
    """
    Check that the installed FaIR is [FAIR_VERSION][(m).]

    Raises
    ------
    FaIRV2VersionError
        The installed FaIR is another version
    """
    fair = import_optional_dependency(
        "fair", requirement="fair", callable_name="check_fair_version", extra="fair-v2"
    )
    if fair.__version__ != FAIR_VERSION:
        msg = f"The FaIR v2 adapters need fair {FAIR_VERSION}, found {fair.__version__}"
        raise FaIRV2VersionError(msg)


@dataclass(frozen=True, kw_only=True)
class FaIRV2AdapterConfiguration:
    """
    Configuration for the FaIR v2 adapters

    Every FaIR v2 adapter takes one of these.
    The same configuration can be used for all of them.
    """

    calibration: FaIRV2Calibration
    """
    Calibration to run (e.g. [FAIR_CALIBRATE_V1_5_0][(p).calibration.])

    There is no default: the calibration is a scientific choice,
    so it has to be made explicitly.
    """

    calibration_dir: Path
    """
    Directory holding the calibration's files

    Every file's hash is checked before it is used,
    so it has to be exactly the published files.
    Use [from_zenodo][(c).] to download them.
    """

    stochastic_run: bool = False
    """
    Whether to run with internal variability (FaIR's stochastic mode)

    If `False` (the default), the members run deterministically.
    If `True`, FaIR adds noise to each member's forcing and temperature,
    drawn with the member's own seed from the calibration.
    So the runs are reproducible, don't depend on how the work is split
    (e.g. `n_workers`), and each member gets the same noise in every experiment.
    """

    n_workers: int = 1
    """
    Number of FaIR runs to do at once

    With `n_workers=1` (and no `executor`),
    everything runs in the calling process,
    e.g. so you can do your own parallelisation around the adapters.
    If `executor` is given, this is the number of pieces the work is split into,
    so set it to the number of the executor's workers you want to use.
    """

    executor: Executor | None = None
    """
    Executor to run FaIR with, e.g. a pool you manage yourself

    If `None`,
    we run FaIR in the calling process if `n_workers` is one,
    otherwise in a pool of `n_workers` processes
    which we make (and shut down) for each call.

    If given, every piece of work is submitted to it
    and we don't shut it down: its lifetime is yours to manage.
    So you can re-use one pool across calls (and adapters),
    rather than starting new processes every time.
    Any [concurrent.futures.Executor][] works,
    e.g. a [concurrent.futures.ProcessPoolExecutor][].
    """

    run_checks: bool = True
    """
    Whether to verify the inputs before running

    The `run_*` functions already do this (it's a duplicate of that layer),
    this is for people who call the adapters directly.
    """

    testing_only_n_members: int | None = None
    """
    Only run the first this many members of the ensemble (for testing only)

    The adapters run the calibration's full ensemble
    (e.g. 841 members for [FAIR_CALIBRATE_V1_5_0][(p).calibration.]).
    This is the escape hatch for tests which can't afford that.
    The members that are run keep their IDs,
    so the result is exactly a subset of a full run.

    /// warning | Use with caution
    If you set this, the outputs are not the calibration's distribution:
    don't use them for anything other than testing.
    ///
    """

    @classmethod
    def from_zenodo(
        cls,
        calibration: FaIRV2Calibration,
        *,
        cache_dir: Path | None = None,
        **kwargs: Any,
    ) -> FaIRV2AdapterConfiguration:
        """
        Make a configuration, downloading the calibration from Zenodo

        Parameters
        ----------
        calibration
            Calibration to run

        cache_dir
            Directory to save the downloads in
            (see [download_calibration][(p).calibration.])

        **kwargs
            Passed to the class constructor (e.g. `n_workers`)

        Returns
        -------
        :
            Initialised configuration which uses the downloaded calibration
        """
        return cls(
            calibration=calibration,
            calibration_dir=download_calibration(calibration, cache_dir=cache_dir),
            **kwargs,
        )

    def load_member_ids(self) -> tuple[int, ...]:
        """
        Load the IDs of the ensemble members to run

        Returns
        -------
        :
            Member IDs, as in the calibration's parameters (in order)
        """
        ids = tuple(
            int(i)
            for i in load_parameters(self.calibration, Path(self.calibration_dir)).index
        )
        if self.testing_only_n_members is not None:
            ids = ids[: self.testing_only_n_members]

        return ids

    def load_history(self) -> pd.DataFrame:
        """
        Load the historical emissions to add in front of the inputs

        We use the history published with the calibration.

        Returns
        -------
        :
            Historical emissions in FaIR's names and units,
            with `variable` and `unit` index levels and integer years as columns.
            Only the species the calibration runs from emissions are kept.
        """
        units = import_optional_dependency(
            "fair.structure.units",
            requirement="fair",
            callable_name="load_history",
            extra="fair-v2",
        )
        directory = Path(self.calibration_dir)
        species_configs = pd.read_csv(
            get_calibration_file(
                self.calibration, directory, self.calibration.species_configs_file
            ),
            index_col=0,
        )
        from_emissions = species_configs.index[
            species_configs["input_mode"] == "emissions"
        ]

        raw = pd.read_csv(
            get_calibration_file(
                self.calibration, directory, self.calibration.historical_emissions_file
            )
        )
        history = raw.set_index(["variable", "unit"]).drop(
            columns=["model", "scenario", "region"]
        )
        history.columns = history.columns.astype(int)
        history = history.loc[
            history.index.get_level_values("variable").isin(from_emissions)
        ]

        # The file's units aren't all spelt as FaIR spells them
        # (e.g. "kt HFC4310/yr" for HFC-4310mee),
        # and FaIR silently mis-converts units it doesn't recognise
        variables = history.index.get_level_values("variable")
        desired = [units.desired_emissions_units[v] for v in variables]
        out = convert_units(history, desired, callable_name="load_history")
        out.index = pd.MultiIndex.from_arrays(
            [variables, desired], names=["variable", "unit"]
        )

        return out


def add_history(emissions: pd.DataFrame, *, history: pd.DataFrame) -> pd.DataFrame:
    """
    Add historical emissions in front of emissions

    Parameters
    ----------
    emissions
        Emissions in FaIR's names and units,
        with `variable` and `unit` index levels and integer years as columns

    history
        Historical emissions, in the same form
        (e.g. from [load_history][(m).FaIRV2AdapterConfiguration.])

    Returns
    -------
    :
        History up to the year before the emissions start, then the emissions

    Raises
    ------
    ValueError
        `emissions` and `history` don't have the same timeseries,
        or the history doesn't reach the year before the emissions start
    """
    if set(emissions.index) != set(history.index):
        msg = (
            "Emissions and history must have the same timeseries. "
            f"Only in emissions: {sorted(set(emissions.index) - set(history.index))}. "
            f"Only in history: {sorted(set(history.index) - set(emissions.index))}"
        )
        raise ValueError(msg)

    first_year = int(emissions.columns[0])
    history = history.loc[:, : first_year - 1]
    if int(history.columns[-1]) != first_year - 1:
        msg = (
            f"The history ends in {history.columns[-1]}, "
            f"it must reach {first_year - 1} (the emissions start in {first_year})"
        )
        raise ValueError(msg)

    return pd.concat([history, emissions.reindex(history.index)], axis="columns")


def run_experiments(
    experiments: Sequence[FaIRExperiment],
    *,
    configuration: FaIRV2AdapterConfiguration,
) -> tuple[OpenSCMRunnerOutput, ...]:
    """
    Run FaIR and convert the results

    Parameters
    ----------
    experiments
        Experiments to run

    configuration
        Configuration to run with

    Returns
    -------
    :
        One output per experiment, in order
    """
    check_fair_version()
    directory = Path(configuration.calibration_dir)
    # Fail now, rather than once per task
    check_calibration(configuration.calibration, directory)

    results = run_fair(
        configuration.calibration,
        directory,
        experiments=experiments,
        member_ids=configuration.load_member_ids(),
        n_workers=configuration.n_workers,
        executor=configuration.executor,
        stochastic_run=configuration.stochastic_run,
    )

    return tuple(
        OpenSCMRunnerOutput(
            members=tuple(
                member
                for chunk_result in experiment_results
                for member in _to_member_results(chunk_result)
            )
        )
        for experiment_results in results
    )


def _to_member_results(result: FaIRTaskResult) -> list[EnsembleMemberResult]:
    """
    Convert the result of running some members to one result per member

    FaIR runs all of a task's members at once,
    so an error fails every one of them.
    A member whose output isn't finite (e.g. it went unstable) fails on its own.
    """
    if result.error is not None:
        return [
            EnsembleMemberResult.from_failure(str(member_id), result.error)
            for member_id in result.member_ids
        ]

    if result.data is None:  # pragma: no cover
        # Can't happen: a task result has either data or an error
        raise AssertionError

    out = []
    for member_id in result.member_ids:
        data = result.data.loc[
            result.data.index.get_level_values("config") == member_id
        ].droplevel("config")
        if not np.isfinite(data.to_numpy()).all():
            msg = f"FaIR's output for member {member_id} isn't finite (NaN or inf)"
            out.append(
                EnsembleMemberResult.from_failure(str(member_id), ValueError(msg))
            )
            continue

        out.append(EnsembleMemberResult.from_success(str(member_id), data))

    return out
