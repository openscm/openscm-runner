from importlib.metadata import PackageNotFoundError
from types import SimpleNamespace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from openscm_runner.adapters.ciceroscm_ar7 import running
from openscm_runner.adapters.ciceroscm_ar7.resources import CiceroResources
from openscm_runner.adapters.ciceroscm_ar7.running import (
    CiceroNotFoundError,
    check_native_version,
    run_native,
)

pytestmark = pytest.mark.ciceroscm


@pytest.fixture
def resources(tmp_path):
    path = tmp_path / "resource"
    path.write_text("[]", encoding="utf-8")
    return CiceroResources(*([path] * 7))


def test_missing_ciceroscm_has_actionable_error(resources, monkeypatch):
    def missing(distribution):
        raise PackageNotFoundError(distribution)

    monkeypatch.setattr(running, "version", missing)
    with pytest.raises(CiceroNotFoundError, match=r"openscm-runner\[ciceroscm\]"):
        run_native(resources, (), [], ("variable",), 1)


@pytest.mark.parametrize("installed", ["2.1.2", "2.1.3rc1", "unknown"])
def test_unsupported_ciceroscm_version_fails(resources, monkeypatch, installed):
    monkeypatch.setattr(running, "version", lambda name: installed)
    with pytest.raises(RuntimeError, match="requires a stable ciceroscm>=2.1.3"):
        run_native(resources, (), [], ("variable",), 1)


def test_exact_native_version_must_match(monkeypatch):
    monkeypatch.setattr(running, "version", lambda name: "2.1.3")
    check_native_version("2.1.3")
    with pytest.raises(RuntimeError, match="Expected ciceroscm 2.1.4"):
        check_native_version("2.1.4")


def test_missing_distribution_runner_has_actionable_error(resources, monkeypatch):
    monkeypatch.setattr(running, "version", lambda name: "2.1.3")

    def missing(module):
        raise ImportError(module)

    monkeypatch.setattr(running, "import_module", missing)
    with pytest.raises(CiceroNotFoundError, match="distribution runner"):
        run_native(resources, (), [], ("variable",), 1)


@pytest.mark.parametrize("workers", [1, 2])
@pytest.mark.parametrize("installed", ["2.1.3", "2.1.3.post1"])
def test_distribution_receives_selected_members_and_worker_count(
    resources, monkeypatch, workers, installed
):
    expected = pd.DataFrame({"value": [1.0]})
    configurations = ({"Index": "member", "parameters": {"value": 1}},)
    scenarios = [{"scenname": "scenario"}]
    calls = []

    class FakeDistribution:
        def __init__(self, distro, json_file_name):
            calls.append((distro, json_file_name))

        def run_over_distribution(self, scendata, output_vars, max_workers):
            calls.append((self.cfgs, scendata, output_vars, max_workers))
            self.cfgs[0]["parameters"]["value"] = 2
            return expected

    monkeypatch.setattr(running, "version", lambda name: installed)
    monkeypatch.setattr(
        running, "import_module", lambda name: SimpleNamespace(DistributionRun=FakeDistribution)
    )
    result = run_native(resources, configurations, scenarios, ("variable",), workers)
    assert_frame_equal(result, expected)
    assert calls[0] == (None, str(resources.posterior))
    assert calls[1][1:] == (scenarios, ["variable"], workers)
    assert configurations[0]["parameters"]["value"] == 1


def test_distribution_must_return_a_dataframe(resources, monkeypatch):
    class FakeDistribution:
        def __init__(self, distro, json_file_name):
            pass

        def run_over_distribution(self, scendata, output_vars, max_workers):
            return None

    monkeypatch.setattr(running, "version", lambda name: "2.1.3")
    monkeypatch.setattr(
        running, "import_module", lambda name: SimpleNamespace(DistributionRun=FakeDistribution)
    )
    with pytest.raises(TypeError, match="must return a pandas DataFrame"):
        run_native(resources, (), [], ("variable",), 1)


def test_executor_runs_ordered_serial_wrapper_tasks(resources, monkeypatch):
    calls = []

    class FakeWrapper:
        def __init__(self, scenariodata):
            self.scenariodata = scenariodata

        def run_over_cfgs(self, configurations, variables):
            calls.append((self.scenariodata, configurations, variables))
            return pd.DataFrame(
                [
                    {
                        "scenario": self.scenariodata["scenname"],
                        "run_id": configuration["Index"],
                    }
                    for configuration in configurations
                ]
            )

    class ImmediateFuture:
        def __init__(self, value):
            self.value = value

        def result(self):
            return self.value

    class ImmediateExecutor:
        def submit(self, function, *args):
            return ImmediateFuture(function(*args))

    monkeypatch.setattr(running, "version", lambda name: "2.1.5")
    monkeypatch.setattr(
        running,
        "import_module",
        lambda name: SimpleNamespace(CSCMParWrapper=FakeWrapper),
    )
    configurations = tuple({"Index": f"member-{index}"} for index in range(4))
    scenarios = [
        {"scenname": "first", "nystart": "invalid"},
        {"scenname": "second"},
    ]

    result = run_native(
        resources,
        configurations,
        scenarios,
        ("temperature",),
        4,
        ImmediateExecutor(),
    )

    assert result[["scenario", "run_id"]].values.tolist() == [
        ["first", "member-0"],
        ["first", "member-1"],
        ["first", "member-2"],
        ["first", "member-3"],
        ["second", "member-0"],
        ["second", "member-1"],
        ["second", "member-2"],
        ["second", "member-3"],
    ]
    assert len(calls) == 4
    assert all(call[2] == ["temperature"] for call in calls)
    assert all(call[0]["nystart"] == 1750 for call in calls)
    assert all(call[0]["nyend"] == 2100 for call in calls)
    assert all(call[0]["emstart"] == 1850 for call in calls)


def test_executor_propagates_wrapper_task_failures(resources, monkeypatch):
    class FakeWrapper:
        def __init__(self, scenariodata):
            pass

        def run_over_cfgs(self, configurations, variables):
            raise RuntimeError("wrapper task failed")

    class DeferredFuture:
        def __init__(self, function, args):
            self.function = function
            self.args = args

        def result(self):
            return self.function(*self.args)

    class DeferredExecutor:
        def submit(self, function, *args):
            return DeferredFuture(function, args)

    monkeypatch.setattr(running, "version", lambda name: "2.1.5")
    monkeypatch.setattr(
        running,
        "import_module",
        lambda name: SimpleNamespace(CSCMParWrapper=FakeWrapper),
    )

    with pytest.raises(RuntimeError, match="wrapper task failed"):
        run_native(
            resources,
            ({"Index": "member"},),
            [{"scenname": "scenario"}],
            ("temperature",),
            1,
            DeferredExecutor(),
        )