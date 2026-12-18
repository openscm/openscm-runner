"""
Unit tests of the FaIR v2 adapters' code paths which don't run FaIR

Mostly error paths and options our integration tests don't use.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from openscm_runner.adapters.fair_v2 import (
    FAIR_CALIBRATE_V1_5_0,
    FaIRV2AdapterAR7Scenario,
    FaIRV2AdapterConfiguration,
    FaIRV2VersionError,
)
from openscm_runner.adapters.fair_v2 import base as base_module
from openscm_runner.adapters.fair_v2 import running as running_module
from openscm_runner.adapters.fair_v2.base import (
    _to_member_results,
    add_history,
    check_fair_version,
)
from openscm_runner.adapters.fair_v2.calibration import FaIRV2Calibration
from openscm_runner.adapters.fair_v2.running import (
    FaIRExperiment,
    FaIRTaskResult,
    _split_contiguous,
    run_fair,
)
from openscm_runner.errors import InvalidInputError
from openscm_runner.output_specs import OutputSpecs

fair = pytest.importorskip("fair")

# These are the FaIR v2 adapters' tests (see docs/development/testing.md)
pytestmark = pytest.mark.fair_v2

NOT_USED_CONFIGURATION_KWARGS: dict[str, Any] = dict(
    calibration=FAIR_CALIBRATE_V1_5_0, calibration_dir=Path("not-used")
)


def test_check_fair_version(monkeypatch: pytest.MonkeyPatch) -> None:
    check_fair_version()

    monkeypatch.setattr(fair, "__version__", "2.2.4")
    with pytest.raises(
        FaIRV2VersionError, match=re.escape("need fair 2.2.5, found 2.2.4")
    ):
        check_fair_version()


def test_run_checks_false_skips_the_input_checks() -> None:
    """
    Without the checks, invalid input gets past the adapter's input checks

    Here, it then fails on the unsupported output variable,
    which the adapter checks before it needs FaIR.
    """
    invalid_input = (pd.DataFrame(),)
    output_specs = OutputSpecs(output_variables=("Not a variable",))

    with_checks = FaIRV2AdapterAR7Scenario(
        configuration=FaIRV2AdapterConfiguration(**NOT_USED_CONFIGURATION_KWARGS)
    )
    with pytest.raises(InvalidInputError):
        with_checks(invalid_input, output_specs=output_specs)

    without_checks = FaIRV2AdapterAR7Scenario(
        configuration=FaIRV2AdapterConfiguration(
            **NOT_USED_CONFIGURATION_KWARGS, run_checks=False
        )
    )
    with pytest.raises(ValueError, match="aren't supported by this adapter"):
        without_checks(invalid_input, output_specs=output_specs)


def test_from_zenodo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[FaIRV2Calibration, Path | None]] = []

    def download(calibration: FaIRV2Calibration, *, cache_dir: Path | None) -> Path:
        calls.append((calibration, cache_dir))
        return tmp_path / "downloaded"

    monkeypatch.setattr(base_module, "download_calibration", download)

    configuration = FaIRV2AdapterConfiguration.from_zenodo(
        FAIR_CALIBRATE_V1_5_0, cache_dir=tmp_path, n_workers=3
    )

    assert calls == [(FAIR_CALIBRATE_V1_5_0, tmp_path)]
    assert configuration.calibration_dir == tmp_path / "downloaded"
    assert configuration.n_workers == 3


def test_load_member_ids(fake_calibration: tuple[FaIRV2Calibration, Path]) -> None:
    calibration, directory = fake_calibration

    all_members = FaIRV2AdapterConfiguration(
        calibration=calibration, calibration_dir=directory
    )
    some_members = FaIRV2AdapterConfiguration(
        calibration=calibration, calibration_dir=directory, testing_only_n_members=2
    )

    assert all_members.load_member_ids() == (10, 20, 30)
    assert some_members.load_member_ids() == (10, 20)


def test_load_history(fake_calibration: tuple[FaIRV2Calibration, Path]) -> None:
    calibration, directory = fake_calibration

    history = FaIRV2AdapterConfiguration(
        calibration=calibration, calibration_dir=directory
    ).load_history()

    # Only the species run from emissions, in FaIR's units
    pd.testing.assert_frame_equal(
        history,
        pd.DataFrame(
            [[1.0, 2.0, 3.0]],
            index=pd.MultiIndex.from_tuples(
                [("CO2 FFI", "Gt CO2/yr")], names=["variable", "unit"]
            ),
            columns=pd.Index([1750, 1751, 1752]),
        ),
    )


def make_timeseries(years: Sequence[int], value: float) -> pd.DataFrame:
    return pd.DataFrame(
        [[value] * len(years)] * 2,
        index=pd.MultiIndex.from_tuples(
            [("CO2 FFI", "Gt CO2/yr"), ("CH4", "Mt CH4/yr")], names=["variable", "unit"]
        ),
        columns=list(years),
    )


def test_add_history() -> None:
    history = make_timeseries(range(1750, 2024), 1.0)
    emissions = make_timeseries(range(2023, 2031), 2.0).iloc[::-1]

    res = add_history(emissions, history=history)

    assert res.columns.tolist() == list(range(1750, 2031))
    # History up to the year before the emissions start, then the emissions
    assert (res.loc[:, :2022] == 1.0).all().all()
    assert (res.loc[:, 2023:] == 2.0).all().all()


def test_add_history_different_timeseries() -> None:
    history = make_timeseries(range(1750, 2024), 1.0)
    emissions = make_timeseries(range(2023, 2031), 2.0).iloc[:1]

    with pytest.raises(ValueError, match=re.escape("Only in history: [('CH4'")):
        add_history(emissions, history=history)


def test_add_history_gap() -> None:
    history = make_timeseries(range(1750, 2024), 1.0)
    emissions = make_timeseries(range(2030, 2041), 2.0)

    with pytest.raises(ValueError, match="it must reach 2029"):
        add_history(emissions, history=history)


def make_output(member_ids: Sequence[int], value: float = 1.0) -> pd.DataFrame:
    """Output as `from_fair_output` returns it"""
    return pd.DataFrame(
        [[value, value] for _ in member_ids],
        index=pd.MultiIndex.from_tuples(
            [
                ("s", "Effective Radiative Forcing", "World", "W/m^2", m)
                for m in member_ids
            ],
            names=["scenario", "variable", "region", "unit", "config"],
        ),
        columns=[2023, 2024],
    )


def test_to_member_results() -> None:
    data = make_output([10, 20])
    data.loc[data.index.get_level_values("config") == 20, 2024] = np.nan

    succeeded, failed = _to_member_results(
        FaIRTaskResult(member_ids=(10, 20), data=data)
    )

    assert succeeded.ensemble_member == "10"
    assert succeeded.data.index.names == ["scenario", "variable", "region", "unit"]
    # A member which isn't finite fails on its own
    assert failed.ensemble_member == "20"
    assert not failed.succeeded
    with pytest.raises(ValueError, match="member 20 isn't finite"):
        _ = failed.data


def test_to_member_results_task_failed() -> None:
    error = RuntimeError("boom")

    res = _to_member_results(FaIRTaskResult(member_ids=(10, 20), error=error))

    # Every member of the task fails, with the task's error
    assert [m.ensemble_member for m in res] == ["10", "20"]
    assert all(m.error is error for m in res)


@pytest.mark.parametrize(
    "n, expected",
    (
        pytest.param(1, [[1, 2, 3, 4, 5]], id="one"),
        pytest.param(2, [[1, 2, 3], [4, 5]], id="uneven"),
        pytest.param(5, [[1], [2], [3], [4], [5]], id="one-each"),
        pytest.param(8, [[1], [2], [3], [4], [5]], id="more-than-items"),
        pytest.param(0, [[1, 2, 3, 4, 5]], id="zero"),
    ),
)
def test_split_contiguous(n: int, expected: list[list[int]]) -> None:
    assert _split_contiguous([1, 2, 3, 4, 5], n) == expected


def make_experiment(name: str) -> FaIRExperiment:
    return FaIRExperiment(
        emissions=pd.DataFrame(),
        output_variables={},
        output_first_year=2023,
        output_last_year=2024,
        experiment_levels={"scenario": name},
    )


def fake_run_experiment(
    calibration: FaIRV2Calibration,
    directory: Path,
    *,
    experiment: FaIRExperiment,
    member_ids: Sequence[int],
    stochastic_run: bool,
) -> pd.DataFrame:
    if experiment.experiment_levels["scenario"] == "fails":
        raise RuntimeError("boom")

    return make_output(member_ids)


@pytest.mark.parametrize(
    "n_workers, use_executor, expected_chunks",
    (
        pytest.param(1, False, [[(10, 20, 30)], [(10, 20, 30)]], id="serial"),
        # Two experiments, so four workers give two chunks each
        pytest.param(
            4, True, [[(10, 20), (30,)], [(10, 20), (30,)]], id="given-executor"
        ),
    ),
)
def test_run_fair(
    monkeypatch: pytest.MonkeyPatch,
    n_workers: int,
    use_executor: bool,
    expected_chunks: list[list[tuple[int, ...]]],
) -> None:
    monkeypatch.setattr(running_module, "run_experiment", fake_run_experiment)
    experiments = [make_experiment("fails"), make_experiment("works")]

    with ThreadPoolExecutor(max_workers=2) as executor:
        res = run_fair(
            FAIR_CALIBRATE_V1_5_0,
            Path("not-used"),
            experiments=experiments,
            member_ids=(10, 20, 30),
            n_workers=n_workers,
            executor=executor if use_executor else None,
        )

    # One list per experiment, one result per chunk, members in order
    assert [[r.member_ids for r in chunks] for chunks in res] == expected_chunks
    # An error is recorded, not raised, and the other experiments still run
    assert all(isinstance(r.error, RuntimeError) for r in res[0])
    assert all(r.error is None for r in res[1])
    pd.testing.assert_frame_equal(
        pd.concat([r.data for r in res[1]]), make_output((10, 20, 30))
    )


@pytest.mark.parametrize("stochastic_run", (False, True))
def test_run_fair_passes_stochastic_run_to_every_task(
    monkeypatch: pytest.MonkeyPatch, stochastic_run: bool
) -> None:
    seen = []

    def record(
        calibration: FaIRV2Calibration,
        directory: Path,
        *,
        experiment: FaIRExperiment,
        member_ids: Sequence[int],
        stochastic_run: bool,
    ) -> pd.DataFrame:
        seen.append(stochastic_run)
        return make_output(member_ids)

    monkeypatch.setattr(running_module, "run_experiment", record)

    with ThreadPoolExecutor(max_workers=2) as executor:
        run_fair(
            FAIR_CALIBRATE_V1_5_0,
            Path("not-used"),
            experiments=[make_experiment("works")],
            member_ids=(10, 20, 30),
            n_workers=2,
            executor=executor,
            stochastic_run=stochastic_run,
        )

    # One task per chunk, each told the same
    assert seen == [stochastic_run, stochastic_run]
