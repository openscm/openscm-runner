"""
Integration tests: the FaIR v2 adapters for AR scenarios

These run FaIR with the real calibration
(downloaded from Zenodo the first time, then cached).
"""

from __future__ import annotations

import functools
import multiprocessing
import re
from collections.abc import Callable
from concurrent.futures import Executor, Future, ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

import numpy as np
import pandas as pd
import pytest

from openscm_runner import run_ar7_scenarios
from openscm_runner.adapters.fair_v2 import (
    FAIR_CALIBRATE_V1_5_0,
    FaIRV2AdapterAR7Scenario,
    FaIRV2AdapterConfiguration,
    download_calibration,
)
from openscm_runner.adapters.fair_v2.base import add_history
from openscm_runner.adapters.fair_v2.calibration import check_calibration
from openscm_runner.adapters.fair_v2.naming import OUTPUT_VARIABLES, to_fair_emissions
from openscm_runner.adapters.fair_v2.running import FaIRExperiment, run_experiment
from openscm_runner.errors import InvalidInputError
from openscm_runner.output_specs import OutputSpecs

# These are the FaIR v2 adapters' tests (see docs/development/testing.md)
pytestmark = pytest.mark.fair_v2

TEST_DATA_DIR = Path(__file__).parents[2] / "test-data"

N_MEMBERS = 2
N_WORKERS = N_MEMBERS

P = ParamSpec("P")
T = TypeVar("T")


@functools.cache
def get_calibration_dir() -> Path:
    """Directory holding the calibration (downloaded once per session)"""
    return download_calibration(FAIR_CALIBRATE_V1_5_0)


def make_configuration(**kwargs: Any) -> FaIRV2AdapterConfiguration:
    return FaIRV2AdapterConfiguration(
        calibration=FAIR_CALIBRATE_V1_5_0,
        calibration_dir=get_calibration_dir(),
        **{"testing_only_n_members": N_MEMBERS, **kwargs},
    )


def load_ar7_scenario() -> pd.DataFrame:
    """An AR7 scenario (the test AR6 scenario from 2023, without Halon1202)"""
    df = pd.read_csv(
        TEST_DATA_DIR / "ar6-scenarios" / "ar6-aim-cge-2-2-en-npi2020-900f.csv"
    )
    df = df[df["variable"] != "Emissions|Halon1202"].set_index(
        ["model", "scenario", "region", "variable", "unit"]
    )
    df.columns = df.columns.astype(int)

    return df.loc[:, 2023:]


def test_calibration_is_the_published_one() -> None:
    check_calibration(FAIR_CALIBRATE_V1_5_0, get_calibration_dir())
    assert len(make_configuration(testing_only_n_members=None).load_member_ids()) == 841


def test_output_types_are_in_the_calibration() -> None:
    species_configs = pd.read_csv(
        get_calibration_dir() / FAIR_CALIBRATE_V1_5_0.species_configs_file,
        index_col=0,
    )
    types = set(species_configs["type"])
    for spec in OUTPUT_VARIABLES.values():
        assert set(spec.types) <= types

    # Our greenhouse gas types are exactly the calibration's greenhouse gases
    ghg = OUTPUT_VARIABLES["Effective Radiative Forcing|Greenhouse Gases"].types
    assert set(species_configs.index[species_configs["type"].isin(ghg)]) == set(
        species_configs.index[species_configs["greenhouse_gas"] == 1]
    )


def test_ar7_scenarios_run() -> None:
    scenario = load_ar7_scenario()

    results = run_ar7_scenarios(
        (scenario,),
        adapters=(FaIRV2AdapterAR7Scenario(configuration=make_configuration()),),
        output_specs=OutputSpecs(output_variables=tuple(OUTPUT_VARIABLES)),
    )

    (output,) = results[0].outputs
    res = output.as_df()

    # The calibration's first members, with their IDs
    assert [m.ensemble_member for m in output.members] == ["941", "2617"]
    assert output.all_succeeded
    # The output covers the input's years only
    assert res.columns.tolist() == scenario.columns.tolist()
    assert set(res.index.get_level_values("model")) == {"AIM/CGE 2.2"}
    assert set(res.index.get_level_values("scenario")) == {"EN_NPi2020_900f"}
    assert set(res.index.get_level_values("variable")) == set(OUTPUT_VARIABLES)
    assert set(res.index.get_level_values("region")) == {"World"}

    temperature = res.xs("Surface Air Temperature Change", level="variable")
    # History is included: warming in 2023 relative to 1750, sensible by 2100
    assert ((temperature[2023] > 0.8) & (temperature[2023] < 2.0)).all()
    assert ((temperature[2100] > 0.5) & (temperature[2100] < 4.0)).all()

    co2 = res.xs("Atmospheric Concentrations|CO2", level="variable")
    assert ((co2[2023] > 400.0) & (co2[2023] < 440.0)).all()

    def erf(variable: str) -> pd.DataFrame:
        return res.xs(variable, level="variable").droplevel("unit")

    # Anthropogenic is everything but the natural forcing
    np.testing.assert_allclose(
        erf("Effective Radiative Forcing|Anthropogenic"),
        erf("Effective Radiative Forcing")
        - erf("Effective Radiative Forcing|Solar")
        - erf("Effective Radiative Forcing|Volcanic"),
        atol=1e-12,
    )


def test_subset_of_members_matches() -> None:
    """Running fewer members gives exactly the same result for those members"""
    scenario = load_ar7_scenario()
    output_specs = OutputSpecs(output_variables=("Surface Air Temperature Change",))

    (two,) = FaIRV2AdapterAR7Scenario(configuration=make_configuration())(
        (scenario,), output_specs=output_specs
    )
    (one,) = FaIRV2AdapterAR7Scenario(
        configuration=make_configuration(testing_only_n_members=1)
    )((scenario,), output_specs=output_specs)

    pd.testing.assert_frame_equal(one.members[0].data, two.members[0].data)


def test_own_pool_matches_serial() -> None:
    scenario = load_ar7_scenario()
    output_specs = OutputSpecs(output_variables=("Surface Air Temperature Change",))

    (serial,) = FaIRV2AdapterAR7Scenario(configuration=make_configuration())(
        (scenario,), output_specs=output_specs
    )
    (pooled,) = FaIRV2AdapterAR7Scenario(
        configuration=make_configuration(n_workers=N_WORKERS)
    )((scenario,), output_specs=output_specs)

    pd.testing.assert_frame_equal(pooled.as_df(), serial.as_df())


def test_stochastic_run() -> None:
    scenario = load_ar7_scenario()
    output_specs = OutputSpecs(output_variables=("Surface Air Temperature Change",))

    def run(**kwargs: Any) -> pd.DataFrame:
        (output,) = FaIRV2AdapterAR7Scenario(
            configuration=make_configuration(**kwargs)
        )((scenario,), output_specs=output_specs)
        return output.as_df()

    deterministic = run()
    stochastic = run(stochastic_run=True)

    # The noise is there: much more year-to-year variability
    assert (stochastic - deterministic).abs().to_numpy().max() > 0.01
    assert (
        stochastic.diff(axis="columns").std(axis="columns")
        > 2 * deterministic.diff(axis="columns").std(axis="columns")
    ).all()
    # Each member's noise comes from its seed in the calibration,
    # so the runs are reproducible and don't depend on how the members are split
    pd.testing.assert_frame_equal(run(stochastic_run=True), stochastic)
    pd.testing.assert_frame_equal(
        run(stochastic_run=True, n_workers=N_WORKERS), stochastic, rtol=1e-12
    )


class RecordingExecutor(Executor):
    """Executor which counts what is submitted to it, then passes it on"""

    def __init__(self, executor: Executor) -> None:
        self.executor = executor
        self.n_submitted = 0

    def submit(
        self, fn: Callable[P, T], /, *args: P.args, **kwargs: P.kwargs
    ) -> Future[T]:
        self.n_submitted += 1

        return self.executor.submit(fn, *args, **kwargs)


@pytest.mark.parametrize(
    "make_executor",
    (
        pytest.param(lambda: ThreadPoolExecutor(max_workers=N_WORKERS), id="threads"),
        pytest.param(
            lambda: ProcessPoolExecutor(
                max_workers=N_WORKERS, mp_context=multiprocessing.get_context("spawn")
            ),
            id="processes",
        ),
    ),
)
def test_given_executor(make_executor: Callable[[], Executor]) -> None:
    """
    Running with an executor we're given gives the same result as running serially

    The executor is used for all the work, isn't shut down and can be re-used.
    """
    scenario = load_ar7_scenario()
    output_specs = OutputSpecs(output_variables=("Surface Air Temperature Change",))

    (expected,) = FaIRV2AdapterAR7Scenario(configuration=make_configuration())(
        (scenario,), output_specs=output_specs
    )

    with make_executor() as pool:
        executor = RecordingExecutor(pool)
        adapter = FaIRV2AdapterAR7Scenario(
            configuration=make_configuration(n_workers=N_WORKERS, executor=executor)
        )
        n_calls = 2
        for _ in range(n_calls):
            (res,) = adapter((scenario,), output_specs=output_specs)
            pd.testing.assert_frame_equal(res.as_df(), expected.as_df())

    # One experiment, so the members are split into `N_WORKERS` pieces each call
    assert executor.n_submitted == n_calls * N_WORKERS


def test_adapter_verifies_inputs() -> None:
    """The adapter offers the same checks as `run_ar7_scenarios`"""
    adapter = FaIRV2AdapterAR7Scenario(configuration=make_configuration())

    with pytest.raises(InvalidInputError, match="first year must be 2023"):
        adapter(
            (load_ar7_scenario().loc[:, 2024:],),
            output_specs=OutputSpecs(output_variables=("Effective Radiative Forcing",)),
        )


def make_emissions() -> pd.DataFrame:
    """The test scenario with history, as FaIR needs it"""
    return add_history(
        to_fair_emissions(load_ar7_scenario()),
        history=make_configuration().load_history(),
    )


def extend(emissions: pd.DataFrame, last_year: int) -> pd.DataFrame:
    """Hold the last value constant up to `last_year`"""
    return emissions.reindex(
        columns=range(int(emissions.columns[0]), last_year + 1), method="ffill"
    )


@pytest.mark.parametrize(
    "change, match",
    (
        pytest.param(
            lambda e: e.loc[:, 1850:], "Emissions must start in 1750", id="late-start"
        ),
        pytest.param(
            lambda e: e.drop("CH4", level="variable"),
            re.escape("Species missing for the calibration: ['CH4']"),
            id="missing-species",
        ),
        pytest.param(
            # The calibration's solar and volcanic forcing end in 2501
            lambda e: extend(e, 2501),
            "Solar forcing in fair-calibrate v1.5.0 doesn't cover",
            id="beyond-forcing",
        ),
    ),
)
def test_run_experiment_errors(
    change: Callable[[pd.DataFrame], pd.DataFrame], match: str
) -> None:
    experiment = FaIRExperiment(
        emissions=change(make_emissions()),
        output_variables={},
        output_first_year=2023,
        output_last_year=2100,
        experiment_levels={},
    )

    with pytest.raises(ValueError, match=match):
        run_experiment(
            FAIR_CALIBRATE_V1_5_0,
            get_calibration_dir(),
            experiment=experiment,
            member_ids=[941],
        )
