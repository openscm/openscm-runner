"""
Running FaIR v2

This is the layer the adapters are built on.
It knows nothing about the experiment protocols:
it takes experiments that are already in FaIR's names and units,
runs them for members of a calibration's ensemble
and converts FaIR's output to our names.
"""

from __future__ import annotations

import multiprocessing
from collections.abc import Mapping, Sequence
from concurrent.futures import Executor, ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from openscm_runner.optional_dependencies import import_optional_dependency

from .calibration import (
    FaIRV2Calibration,
    get_calibration_file,
    load_parameters,
    load_prescribed_forcing,
)
from .naming import FaIROutput, from_fair_output

FAIR_START_YEAR = 1750
"""
First year FaIR runs

The calibration starts from pre-industrial conditions in this year,
so every experiment's emissions (history included) must start in it.
"""

FAIR_SCENARIO = "experiment"
"""
FaIR's name for the (only) scenario in each run

Each FaIR run holds a single experiment (see [run_fair][(m).]).
"""


@dataclass(frozen=True, kw_only=True)
class FaIRExperiment:
    """
    One experiment, i.e. everything needed to run it except the ensemble members
    """

    emissions: pd.DataFrame
    """Emissions to run"""

    output_variables: Mapping[str, FaIROutput]
    """Output variables to return: our name to how to get it from FaIR"""

    output_first_year: int
    """First year of output to return"""

    output_last_year: int
    """Last year of output to return"""

    experiment_levels: Mapping[str, Any]
    """
    Index levels (and their values) that identify the experiment

    These are added to the output.
    """


@dataclass(frozen=True)
class FaIRTask:
    """Some ensemble members of one experiment, to be run in one FaIR run"""

    experiment: FaIRExperiment
    """Experiment to run"""

    member_ids: tuple[int, ...]
    """IDs of the ensemble members to run (as in the calibration's parameters)"""

    stochastic_run: bool = False
    """Whether to run with internal variability (FaIR's stochastic mode)"""


@dataclass(frozen=True)
class FaIRTaskResult:
    """
    Result of running one task

    FaIR runs all of a task's members at once,
    so an error fails the whole task.
    """

    member_ids: tuple[int, ...]
    """IDs of the ensemble members that were run"""

    data: pd.DataFrame | None = None
    """
    Output (our names), `None` if the task failed

    Has a `config` index level giving each row's member ID.
    """

    error: Exception | None = None
    """Error raised for this task, `None` if it succeeded"""


def run_experiment(
    calibration: FaIRV2Calibration,
    directory: Path,
    *,
    experiment: FaIRExperiment,
    member_ids: Sequence[int],
    stochastic_run: bool = False,
) -> pd.DataFrame:
    """
    Run one experiment for some ensemble members

    Parameters
    ----------
    calibration
        Calibration to run

    directory
        Directory holding the calibration's files

    experiment
        Experiment to run

    member_ids
        IDs of the ensemble members to run (as in the calibration's parameters)

    stochastic_run
        Whether to run with internal variability (FaIR's stochastic mode,
        with each member's seed from the calibration).
        If `False`, the members run deterministically.

    Returns
    -------
    :
        Output (our names), with a `config` index level giving each row's member ID

    Raises
    ------
    ValueError
        The emissions don't start in [FAIR_START_YEAR][(m).],
        aren't exactly the species the calibration runs from emissions,
        or the prescribed forcing doesn't cover the run
    """
    fair = import_optional_dependency(
        "fair", requirement="fair", callable_name="run_experiment", extra="fair-v2"
    )

    emissions = experiment.emissions
    years = [int(y) for y in emissions.columns]
    start_year, end_year = years[0], years[-1]
    # TODO: should we guard against this?
    if start_year != FAIR_START_YEAR:
        msg = (
            f"Emissions must start in {FAIR_START_YEAR} (add history), "
            f"they start in {start_year}"
        )
        raise ValueError(msg)

    parameters_file = get_calibration_file(
        calibration, directory, calibration.parameters_file
    )
    species_configs_file = get_calibration_file(
        calibration, directory, calibration.species_configs_file
    )
    parameters = load_parameters(calibration, directory).loc[list(member_ids)]
    prescribed_forcing = load_prescribed_forcing(calibration, directory)

    species, properties = fair.io.read_properties(filename=species_configs_file)
    from_emissions = {
        s for s, p in properties.items() if p["input_mode"] == "emissions"
    }
    supplied = set(emissions.index.get_level_values("variable"))
    if supplied != from_emissions:
        msg = (
            "Species missing for the calibration: "
            f"{sorted(from_emissions - supplied)}. "
            "Species the calibration doesn't run from emissions: "
            f"{sorted(supplied - from_emissions)}"
        )
        raise ValueError(msg)

    # TODO: check. Should it be customisable?
    # The calibration's CH4 lifetime depends on other species,
    # which FaIR's default "leach2021" ignores
    f = fair.FAIR(ch4_method="thornhill2021")
    f.define_time(start_year, end_year + 1, 1)
    f.define_scenarios([FAIR_SCENARIO])
    f.define_configs(list(member_ids))
    f.define_species(species, properties)
    f.allocate()
    f.fill_species_configs(filename=species_configs_file)
    f.override_defaults(parameters_file)
    # The calibration sets stochastic_run (and a seed) for every member,
    # so this decides whether the noise is used
    f.climate_configs["stochastic_run"][:] = stochastic_run

    fair.interface.initialise(
        f.concentration, f.species_configs["baseline_concentration"]
    )
    for state in (
        f.forcing,
        f.temperature,
        f.cumulative_emissions,
        f.airborne_emissions,
        f.ocean_heat_content_change,
    ):
        fair.interface.initialise(state, 0)

    fair_emissions = emissions.reset_index().assign(
        scenario=FAIR_SCENARIO, region="World"
    )
    fair_emissions = fair_emissions[
        ["scenario", "region", "variable", "unit", *emissions.columns]
    ]
    # FaIR interpolates emissions onto its timepoints (mid-year),
    # so the value for year y must be labelled y + 0.5
    # (labelled y, FaIR would use the mean of years y and y + 1)
    fair_emissions.columns = [
        *fair_emissions.columns[:4],
        *(str(y + 0.5) for y in years),
    ]
    f.fill_from_pandas("emissions", fair_emissions)

    for specie, forcing in prescribed_forcing.items():
        values = forcing.reindex(f.timebounds).to_numpy()
        if np.isnan(values).any():
            msg = (
                f"{specie} forcing in fair-calibrate v{calibration.version} "
                f"doesn't cover {f.timebounds[0]}-{f.timebounds[-1]}"
            )
            raise ValueError(msg)

        # FaIR doesn't apply forcing_scale to prescribed forcing
        scale = parameters[f"forcing_scale[{specie}]"].to_numpy()
        fair.interface.fill(
            f.forcing, values[:, None, None] * scale[None, None, :], specie=specie
        )

    f.run(progress=False)

    return from_fair_output(
        f,
        scenario=FAIR_SCENARIO,
        output_variables=experiment.output_variables,
        species_types={s: p["type"] for s, p in properties.items()},
        first_year=experiment.output_first_year,
        last_year=experiment.output_last_year,
        experiment_levels=experiment.experiment_levels,
    )


def _run_task(
    calibration: FaIRV2Calibration, directory: Path, task: FaIRTask
) -> FaIRTaskResult:
    """
    Run one task

    The error, if any, is caught and recorded, so the other tasks still run.
    """
    try:
        data = run_experiment(
            calibration,
            directory,
            experiment=task.experiment,
            member_ids=task.member_ids,
            stochastic_run=task.stochastic_run,
        )
    except Exception as exc:
        return FaIRTaskResult(member_ids=task.member_ids, error=exc)

    return FaIRTaskResult(member_ids=task.member_ids, data=data)


def _split_contiguous(items: Sequence[Any], n: int) -> list[list[Any]]:
    """Split `items` into (at most) `n` contiguous chunks of near-equal size"""
    n = max(1, min(n, len(items)))
    size, remainder = divmod(len(items), n)
    chunks = []
    start = 0
    for i in range(n):
        stop = start + size + (1 if i < remainder else 0)
        chunks.append(list(items[start:stop]))
        start = stop

    return chunks


def _run_tasks(
    calibration: FaIRV2Calibration,
    directory: Path,
    tasks: Sequence[FaIRTask],
    *,
    executor: Executor,
) -> list[FaIRTaskResult]:
    """Run tasks with an executor, returning the results in the same order"""
    futures = [
        executor.submit(_run_task, calibration, directory, task) for task in tasks
    ]

    return [f.result() for f in futures]


def run_fair(  # noqa: PLR0913
    calibration: FaIRV2Calibration,
    directory: Path,
    *,
    experiments: Sequence[FaIRExperiment],
    member_ids: Sequence[int],
    n_workers: int = 1,
    executor: Executor | None = None,
    stochastic_run: bool = False,
) -> list[list[FaIRTaskResult]]:
    """
    Run every ensemble member for every experiment

    Each FaIR run holds one experiment and a contiguous chunk of the members.

    Parameters
    ----------
    calibration
        Calibration to run

    directory
        Directory holding the calibration's files

    experiments
        Experiments to run

    member_ids
        IDs of the ensemble members to run for each experiment
        (as in the calibration's parameters)

    n_workers
        Number of FaIR runs to do at once.
        If `executor` is given, the number of pieces to split the work into
        (i.e. the number of the executor's workers to use).

    executor
        Executor to run FaIR with.
        If `None`, we run FaIR in this process if `n_workers` is one,
        otherwise in a pool of `n_workers` processes which we make for this call.
        If given, we submit every piece of work to it and don't shut it down
        (its lifetime is yours to manage).

    stochastic_run
        Whether to run with internal variability (FaIR's stochastic mode).
        Each member's noise comes from its own seed,
        so the results don't depend on how the members are split.

    Returns
    -------
    :
        For each experiment (in order), the result of each chunk of members
        (in order, so together they are `member_ids` in order).
        Chunks that failed have their error recorded rather than raised.
    """
    # TODO: If too slow think about batching experiments.
    # FaIR can run several experiments (as scenarios) in one run.
    # The run time doesn't improve (it scales with the number of scenarios),
    # but the set up (~8 s for 841 members, mostly `override_defaults`)
    # is paid once per run instead of once per experiment.

    # Split each experiment's members so all the workers are used,
    # even if there is only one experiment.
    # The chunks are contiguous, so concatenating their results
    # gives the members back in order.
    n_chunks = max(1, n_workers // max(1, len(experiments)))
    tasks_by_experiment = [
        [
            FaIRTask(
                experiment=experiment,
                member_ids=tuple(chunk),
                stochastic_run=stochastic_run,
            )
            for chunk in _split_contiguous(member_ids, n_chunks)
        ]
        for experiment in experiments
    ]
    tasks = [task for tasks in tasks_by_experiment for task in tasks]

    if executor is not None:
        task_results = _run_tasks(calibration, directory, tasks, executor=executor)
    elif n_workers <= 1 or len(tasks) == 1:
        task_results = [_run_task(calibration, directory, task) for task in tasks]
    else:
        with ProcessPoolExecutor(
            max_workers=min(n_workers, len(tasks)),
            mp_context=multiprocessing.get_context("spawn"),
        ) as pool:
            task_results = _run_tasks(calibration, directory, tasks, executor=pool)

    # `task_results` is in the same order as `tasks`,
    # so we can regroup by experiment without any extra bookkeeping
    task_results_iter = iter(task_results)

    return [
        [next(task_results_iter) for _ in experiment_tasks]
        for experiment_tasks in tasks_by_experiment
    ]
