"""
Unit tests of the MAGICC AR6 adapters' code paths which don't need MAGICC

Mostly error paths and options our integration tests don't use.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from openscm_runner.adapters.magicc_ar6 import (
    MAGICCAR6AdapterAR6Scenario,
    MAGICCAR6AdapterAR6ScenarioAnthropogenicOnly,
    MAGICCAR6AdapterAR6ScenarioCO2ForcingOnly,
    MAGICCAR6AdapterConfiguration,
    MAGICCAR6AdapterERFDrivenFromEquilibrium,
)
from openscm_runner.adapters.magicc_ar6 import base as base_module
from openscm_runner.adapters.magicc_ar6.ar_scenarios import with_missing_emissions
from openscm_runner.adapters.magicc_ar6.base import (
    MAGICCAR6Experiment,
    _to_member_result,
)
from openscm_runner.adapters.magicc_ar6.ensemble import load_ar6_ensemble
from openscm_runner.adapters.magicc_ar6.naming import EMISSIONS_VARIABLES
from openscm_runner.adapters.magicc_ar6.running import (
    EnsembleMember,
    MAGICCMemberResult,
)
from openscm_runner.errors import InvalidInputError
from openscm_runner.output_specs import OutputSpecs

# These are the MAGICC AR6 adapters' tests (see docs/development/testing.md)
pytestmark = pytest.mark.magicc_ar6

NOT_USED_CONFIGURATION_KWARGS: dict[str, Any] = dict(
    magicc_root=Path("not-used"), ar6_probabilistic_distribution=Path("not-used")
)


@pytest.mark.parametrize(
    "adapter_cls",
    (
        pytest.param(MAGICCAR6AdapterAR6Scenario, id="ar6-scenario"),
        pytest.param(
            MAGICCAR6AdapterAR6ScenarioAnthropogenicOnly,
            id="ar6-scenario-anthropogenic-only",
        ),
        pytest.param(
            MAGICCAR6AdapterAR6ScenarioCO2ForcingOnly,
            id="ar6-scenario-co2-forcing-only",
        ),
        pytest.param(MAGICCAR6AdapterERFDrivenFromEquilibrium, id="erf"),
    ),
)
def test_run_checks_false_skips_the_input_checks(adapter_cls: type) -> None:
    """
    Without the checks, invalid input gets past the adapter's input checks

    Here, it then fails on the unsupported output variable,
    which the adapters check before they need MAGICC.
    """
    invalid_input = (pd.DataFrame(),)
    output_specs = OutputSpecs(output_variables=("Not a variable",))

    with_checks = adapter_cls(
        configuration=MAGICCAR6AdapterConfiguration(**NOT_USED_CONFIGURATION_KWARGS)
    )
    with pytest.raises(InvalidInputError):
        with_checks(invalid_input, output_specs=output_specs)

    without_checks = adapter_cls(
        configuration=MAGICCAR6AdapterConfiguration(
            **NOT_USED_CONFIGURATION_KWARGS, run_checks=False
        )
    )
    with pytest.raises(ValueError, match="aren't supported by this adapter"):
        without_checks(invalid_input, output_specs=output_specs)


# Just actually load all the ensemble members and check that all 600 are loaded,
# don't check the loaded values.
def test_load_ensemble_all_members(monkeypatch: pytest.MonkeyPatch) -> None:
    ensemble = tuple(EnsembleMember(id=str(i), configuration={}) for i in range(5))
    monkeypatch.setattr(base_module, "load_ar6_ensemble", lambda path: ensemble)

    configuration = MAGICCAR6AdapterConfiguration(**NOT_USED_CONFIGURATION_KWARGS)
    assert configuration.load_ensemble() == ensemble

    first_two = MAGICCAR6AdapterConfiguration(
        **NOT_USED_CONFIGURATION_KWARGS, testing_only_n_members=2
    )
    assert first_two.load_ensemble() == ensemble[:2]


def test_load_ar6_ensemble_wrong_file(tmp_path: Path) -> None:
    path = tmp_path / "not-the-distribution.json"
    path.write_text('{"configurations": []}')

    with pytest.raises(ValueError, match="isn't the AR6 probabilistic distribution"):
        load_ar6_ensemble(path)


def test_member_result_output_conversion_failure() -> None:
    """If MAGICC's output can't be converted, that member fails (not the run)"""
    experiment = MAGICCAR6Experiment(
        files={},
        settings={},
        start_year=1850,
        end_year=1855,
        output_first_year=1850,
        output_last_year=1850,
        output_variables={"Surface Air Temperature Change": "SURFACE_TEMP"},
        experiment_levels={},
    )
    # No SURFACE_TEMP in the output
    raw = pd.DataFrame(
        [[0.0]],
        index=pd.MultiIndex.from_tuples(
            [("CO2_CONC", "GLOBAL", "ppm")], names=["variable", "region", "unit"]
        ),
        columns=[1850],
    )

    res = _to_member_result(
        MAGICCMemberResult(member_id="0", data=raw), experiment=experiment
    )

    assert not res.succeeded
    assert isinstance(res.error, KeyError)


def test_with_missing_emissions_nothing_missing() -> None:
    emissions = pd.DataFrame(
        [[1.0, 1.0] for _ in EMISSIONS_VARIABLES.values()],
        index=pd.MultiIndex.from_tuples(
            [(spec.gas, spec.unit) for spec in EMISSIONS_VARIABLES.values()],
            names=["variable", "unit"],
        ),
        columns=[2015, 2016],
    )

    res = with_missing_emissions(emissions, fill_values={})

    pd.testing.assert_frame_equal(res, emissions)
