"""
Tests of the SCM4OPT adapters' own logic

They run SCM4OPT (it is fast), with a few ensemble members.
"""

from __future__ import annotations

import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from openscm_runner import OutputSpecs, run_erf_driven_from_equilibrium
from openscm_runner.adapters.scm4opt_v4 import (
    CALIBRATIONS,
    SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial,
    SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial,
    SCM4OPTAdapterConfiguration,
    SCM4OPTAdapterERFDrivenFromEquilibrium,
    SCM4OPTResourceError,
    base,
)
from openscm_runner.adapters.scm4opt_v4.base import RESOURCE_SHA256
from openscm_runner.adapters.scm4opt_v4.naming import (
    COUPLED_OUTPUT_VARIABLES,
    ERF_OUTPUT_VARIABLES,
    get_input_timeseries,
)
from openscm_runner.cmip_pre_industrial_branch import (
    run_co2_concentration_driven_from_cmip7_pre_industrial,
    run_co2_emission_driven_from_cmip7_pre_industrial,
)

api = pytest.importorskip("scm4opt.api")
PACKAGE_DATA_DIR = pytest.importorskip("scm4opt.core.config").PACKAGE_DATA_DIR

pytestmark = pytest.mark.scm4opt_v4

YEARS = list(range(1850, 1900))
TAS = "Surface Air Temperature Change"


def make_input(scenario: str, variable: str, unit: str, values) -> pd.DataFrame:
    """One input, with an extra index level that identifies the experiment"""
    return pd.DataFrame(
        [np.broadcast_to(np.asarray(values, dtype=float), len(YEARS))],
        index=pd.MultiIndex.from_tuples(
            [("a-model", scenario, variable, "World", unit)],
            names=["model", "scenario", "variable", "region", "unit"],
        ),
        columns=YEARS,
    )


def make_erf(value: float = 3.7) -> pd.DataFrame:
    return make_input("step", "Effective Radiative Forcing", "W/m^2", value)


def run_erf(configuration: SCM4OPTAdapterConfiguration, *inputs: pd.DataFrame):
    adapter = SCM4OPTAdapterERFDrivenFromEquilibrium(configuration=configuration)
    return run_erf_driven_from_equilibrium(
        inputs or (make_erf(),),
        adapters=(adapter,),
        output_specs=OutputSpecs(output_variables=(TAS, "Heat Uptake")),
    )


def test_supported_outputs_are_scm4opt_outputs():
    """Every supported output maps to an output SCM4OPT provides"""
    assert set(ERF_OUTPUT_VARIABLES.values()) <= api.ERF_OUTPUT_VARIABLES
    coupled = api.coupled_output_variables(PACKAGE_DATA_DIR)
    assert set(COUPLED_OUTPUT_VARIABLES.values()) <= coupled


def test_configuration_checks():
    with pytest.raises(ValueError, match="Unknown calibration"):
        SCM4OPTAdapterConfiguration(calibration="not-a-calibration")

    with pytest.raises(ValueError, match="n_workers must be at least 1"):
        SCM4OPTAdapterConfiguration(n_workers=0)

    assert SCM4OPTAdapterConfiguration().calibration in CALIBRATIONS


def test_members_keep_their_ids_and_order():
    results = run_erf(SCM4OPTAdapterConfiguration(testing_only_n_members=3))
    members = results[0].outputs[0].members
    assert [m.ensemble_member for m in members] == ["000000", "000001", "000002"]

    df = results[0].outputs[0].as_df()
    # The experiment's index levels are kept, years are the input's
    assert list(df.index.names) == [
        "ensemble_member",
        "model",
        "scenario",
        "variable",
        "region",
        "unit",
    ]
    assert df.columns.tolist() == YEARS
    assert set(df.index.get_level_values("unit")) == {"K", "ZJ/yr"}


@pytest.mark.slow
def test_full_ensemble():
    results = run_erf(SCM4OPTAdapterConfiguration())
    results.raise_if_any_failed()
    assert len(results[0].outputs[0].members) == 500


@pytest.mark.parametrize("n_workers", (1, 2))
def test_workers_and_executor_give_the_same_results(n_workers):
    serial = (
        run_erf(SCM4OPTAdapterConfiguration(testing_only_n_members=2))[0]
        .outputs[0]
        .as_df()
    )
    pool = (
        run_erf(SCM4OPTAdapterConfiguration(testing_only_n_members=2, n_workers=2))[0]
        .outputs[0]
        .as_df()
    )
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        given = (
            run_erf(
                SCM4OPTAdapterConfiguration(testing_only_n_members=2, executor=executor)
            )[0]
            .outputs[0]
            .as_df()
        )

    pd.testing.assert_frame_equal(serial, pool)
    pd.testing.assert_frame_equal(serial, given)


def test_one_output_per_input_in_order():
    results = run_erf(
        SCM4OPTAdapterConfiguration(testing_only_n_members=1),
        make_erf(1.0),
        make_erf(4.0).rename({"step": "big"}, level="scenario"),
    )
    first, second = (o.as_df() for o in results[0].outputs)
    assert first.index.get_level_values("scenario")[0] == "step"
    assert second.index.get_level_values("scenario")[0] == "big"
    assert (
        second.xs(TAS, level="variable").to_numpy()
        > first.xs(TAS, level="variable").to_numpy()
    ).all()


@pytest.mark.parametrize("executor", (False, True))
def test_failed_member_is_recorded(monkeypatch, executor):
    """A member that fails is recorded with its error, the others are kept"""
    original = api.run_erf_driven

    def failing(erf, member, **kwargs):
        if member.id == "000001":
            raise FloatingPointError
        return original(erf, member, **kwargs)

    monkeypatch.setattr(api, "run_erf_driven", failing)
    if executor:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = run_erf(
                SCM4OPTAdapterConfiguration(testing_only_n_members=3, executor=pool)
            )
    else:
        results = run_erf(SCM4OPTAdapterConfiguration(testing_only_n_members=3))

    members = results[0].outputs[0].members
    assert [m.succeeded for m in members] == [True, False, True]
    assert isinstance(members[1].error, FloatingPointError)
    assert not results.all_succeeded


def test_resources_are_checked(tmp_path: Path):
    """The input files must be exactly the expected ones"""
    package_data = PACKAGE_DATA_DIR
    for rel in RESOURCE_SHA256:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(package_data / rel, tmp_path / rel)

    ok = SCM4OPTAdapterConfiguration(data_dir=tmp_path, testing_only_n_members=1)
    assert len(ok.load_members()) == 1

    rel = next(iter(RESOURCE_SHA256))
    (tmp_path / rel).write_text("changed")
    with pytest.raises(SCM4OPTResourceError, match="SHA-256"):
        ok.load_members()

    (tmp_path / rel).unlink()
    with pytest.raises(SCM4OPTResourceError, match="doesn't exist"):
        ok.load_members()


def test_member_list_is_checked(monkeypatch):
    monkeypatch.setitem(base.CALIBRATIONS, "rcmip3-constrained-500", "0" * 64)
    with pytest.raises(SCM4OPTResourceError, match=r"rcmip_unc\.txt has SHA-256"):
        SCM4OPTAdapterConfiguration().load_members()


def test_input_units_are_converted():
    mt = make_input("x", "Emissions|CO2|Fossil", "Mt CO2/yr", 36644.0)
    gtc = make_input(
        "x", "Emissions|CO2|Fossil", "GtC/yr", 36644.0 * 12.011 / 44.009 / 1000
    )
    a = get_input_timeseries(mt, "Emissions|CO2|Fossil", "Mt CO2/yr", callable_name="t")
    b = get_input_timeseries(
        gtc, "Emissions|CO2|Fossil", "Mt CO2/yr", callable_name="t"
    )
    np.testing.assert_allclose(a.to_numpy(), b.to_numpy(), rtol=1e-3)
    assert a.index.tolist() == YEARS

    with pytest.raises(ValueError, match="exactly one"):
        get_input_timeseries(
            pd.concat([mt, mt]), "Emissions|CO2|Fossil", "Mt CO2/yr", callable_name="t"
        )


def test_co2_only_adapters():
    """The CO2-only adapters run; CO2 held at pre-industrial gives no warming"""
    configuration = SCM4OPTAdapterConfiguration(testing_only_n_members=2)
    pi = api.pre_industrial_co2(api.load_members()[0], PACKAGE_DATA_DIR)
    conc = SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial(
        configuration=configuration
    )
    results = run_co2_concentration_driven_from_cmip7_pre_industrial(
        co2_concentrations=(
            make_input("pi", "Atmospheric Concentrations|CO2", "ppm", pi),
        ),
        adapters=(conc,),
        output_specs=OutputSpecs(
            output_variables=(TAS, "Effective Radiative Forcing|CO2")
        ),
    )
    results.raise_if_any_failed()
    assert np.abs(results[0].outputs[0].as_df().to_numpy()).max() < 1e-2

    emis = SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial(
        configuration=SCM4OPTAdapterConfiguration(
            testing_only_n_members=2, co2_log=True
        )
    )
    results = run_co2_emission_driven_from_cmip7_pre_industrial(
        co2_emissions=(make_input("flat10", "Emissions|CO2|Fossil", "GtC/yr", 10.0),),
        adapters=(emis,),
        output_specs=OutputSpecs(output_variables=("Atmospheric Concentrations|CO2",)),
    )
    results.raise_if_any_failed()
    co2 = results[0].outputs[0].as_df().to_numpy()
    assert (co2[:, -1] > co2[:, 0] + 50).all()
