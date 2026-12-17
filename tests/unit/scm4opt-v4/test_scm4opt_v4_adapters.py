"""
Tests of the SCM4OPT adapters' own logic

They run SCM4OPT (it is fast), with a few ensemble members.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest

from openscm_runner import OutputSpecs, run_erf_driven_from_equilibrium
from openscm_runner.adapters.scm4opt_v4 import (
    SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial,
    SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial,
    SCM4OPTAdapterConfiguration,
    SCM4OPTAdapterERFDrivenFromEquilibrium,
    SCM4OPTResourceError,
    base,
)
from openscm_runner.adapters.scm4opt_v4.base import MEMBER_LIST
from openscm_runner.adapters.scm4opt_v4.naming import (
    COUPLED_OUTPUT_VARIABLES,
    ERF_OUTPUT_VARIABLES,
    get_inputs,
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
ERF_CO2 = "Effective Radiative Forcing|CO2"

CMIP7_PRE_INDUSTRIAL_CO2 = 284.29727
"""
CMIP7 pre-industrial (1850) CO2 concentration [ppm]

The global annual mean of 1850 in the CMIP7 greenhouse gas concentrations
(input4MIPs, `CR-CMIP-1-0-0`), as in RCMIP phase 3's piControl (protocol v3.0.2).
"""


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


def test_each_output_has_one_name():
    """No output is offered under two names"""
    for supported in (ERF_OUTPUT_VARIABLES, COUPLED_OUTPUT_VARIABLES):
        assert len(set(supported.values())) == len(supported)


def test_configuration_checks():
    with pytest.raises(ValueError, match="n_workers must be at least 1"):
        SCM4OPTAdapterConfiguration(n_workers=0)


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


def test_resources_are_checked(monkeypatch):
    """The member list and input files must be exactly the expected ones"""
    configuration = SCM4OPTAdapterConfiguration(testing_only_n_members=1)
    assert len(configuration.load_members()) == 1

    monkeypatch.setitem(base.RESOURCE_SHA256, MEMBER_LIST.as_posix(), "0" * 64)
    with pytest.raises(SCM4OPTResourceError, match=r"rcmip_unc\.txt has SHA-256"):
        configuration.load_members()

    monkeypatch.delitem(base.RESOURCE_SHA256, MEMBER_LIST.as_posix())
    monkeypatch.setitem(base.RESOURCE_SHA256, "RCMIP3/not-there.csv", "0" * 64)
    with pytest.raises(SCM4OPTResourceError, match="doesn't exist"):
        configuration.load_members()


def test_input_units_are_converted():
    mt = make_input("x", "Emissions|CO2|Fossil", "Mt CO2/yr", 36644.0)
    gtc = make_input(
        "x", "Emissions|CO2|Fossil", "GtC/yr", 36644.0 * 12.011 / 44.009 / 1000
    )
    units = {"Emissions|CO2|Fossil": "Mt CO2/yr"}
    a = get_inputs(mt, units, callable_name="t")
    b = get_inputs(gtc, units, callable_name="t")
    pd.testing.assert_index_equal(a.index, b.index)
    np.testing.assert_allclose(a.to_numpy(), b.to_numpy(), rtol=1e-3)
    assert a.index.names == ["variable", "region", "unit"]
    assert a.index.tolist() == [("Emissions|CO2|Fossil", "World", "Mt CO2/yr")]
    assert a.columns.tolist() == YEARS

    with pytest.raises(ValueError, match="exactly one"):
        get_inputs(pd.concat([mt, mt]), units, callable_name="t")


def test_inputs_can_have_several_variables():
    """Inputs with several timeseries give each requested one, in order"""
    inp = pd.concat(
        [
            make_input("x", "Emissions|CO2|Fossil", "GtC/yr", 10.0),
            make_input("x", "Emissions|CH4", "Mt CH4/yr", 300.0),
            make_input("x", "Emissions|N2O", "kt N2O/yr", 8000.0),
        ]
    )
    out = get_inputs(
        inp,
        {"Emissions|CH4": "Mt CH4/yr", "Emissions|CO2|Fossil": "Mt CO2/yr"},
        callable_name="t",
    )
    assert out.index.get_level_values("variable").tolist() == [
        "Emissions|CH4",
        "Emissions|CO2|Fossil",
    ]
    np.testing.assert_allclose(out.iloc[0], 300.0)
    np.testing.assert_allclose(out.iloc[1], 10.0 * 44.009 / 12.011 * 1000, rtol=1e-3)


def test_model_pre_industrial_co2_is_cmip7():
    """SCM4OPT's pre-industrial CO2 is exactly CMIP7's, for every member"""
    for member in api.load_members()[:10]:
        assert api.pre_industrial_co2(member, PACKAGE_DATA_DIR) == (
            CMIP7_PRE_INDUSTRIAL_CO2
        )


def test_co2_held_at_cmip7_pre_industrial_gives_no_warming():
    """
    CO2 held at its CMIP7 pre-industrial value gives no CO2 forcing and no warming

    The CO2 forcing is exactly zero.
    The temperature isn't exactly zero, because some of SCM4OPT's forcing terms
    start slightly off its pre-industrial state (the calibrated physics are kept,
    see the `cmip_pre_industrial_branch` module of the adapters):
    over 500 years it stays within 2e-3 K for every member,
    for these members and years within 1e-3 K.
    """
    configuration = SCM4OPTAdapterConfiguration(testing_only_n_members=2)
    conc = SCM4OPTAdapterCO2ConcentrationDrivenFromCMIP7PreIndustrial(
        configuration=configuration
    )
    results = run_co2_concentration_driven_from_cmip7_pre_industrial(
        co2_concentrations=(
            make_input(
                "pi", "Atmospheric Concentrations|CO2", "ppm", CMIP7_PRE_INDUSTRIAL_CO2
            ),
        ),
        adapters=(conc,),
        output_specs=OutputSpecs(output_variables=(TAS, ERF_CO2)),
    )
    results.raise_if_any_failed()
    df = results[0].outputs[0].as_df()
    assert (df.xs(ERF_CO2, level="variable").to_numpy() == 0.0).all()
    assert np.abs(df.xs(TAS, level="variable").to_numpy()).max() < 1e-3


def test_co2_emission_driven_adapter():
    """Emitting CO2 raises the CO2 concentration"""
    emis = SCM4OPTAdapterCO2EmissionDrivenFromCMIP7PreIndustrial(
        configuration=SCM4OPTAdapterConfiguration(testing_only_n_members=2)
    )
    results = run_co2_emission_driven_from_cmip7_pre_industrial(
        co2_emissions=(make_input("flat10", "Emissions|CO2|Fossil", "GtC/yr", 10.0),),
        adapters=(emis,),
        output_specs=OutputSpecs(output_variables=("Atmospheric Concentrations|CO2",)),
    )
    results.raise_if_any_failed()
    co2 = results[0].outputs[0].as_df().to_numpy()
    assert (co2[:, -1] > co2[:, 0] + 50).all()
