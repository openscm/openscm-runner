from importlib.metadata import PackageNotFoundError
from types import SimpleNamespace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from openscm_runner.adapters.ciceroscm import running
from openscm_runner.adapters.ciceroscm.resources import CiceroResources
from openscm_runner.adapters.ciceroscm.running import (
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