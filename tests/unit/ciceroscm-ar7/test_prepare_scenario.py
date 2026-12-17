import json
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from openscm_runner import OutputSpecs, run_ar7_scenarios
from openscm_runner.adapters.ciceroscm_ar7 import (
    CiceroAdapterConfiguration,
    CiceroAR7ScenarioAdapter,
)
from openscm_runner.adapters.ciceroscm_ar7 import ar_scenarios as cicero_ar_scenarios
from openscm_runner.adapters.ciceroscm_ar7 import emissions as cicero_emissions
from openscm_runner.adapters.ciceroscm_ar7.emissions import GasSpec, cicero_emissions_unit
from openscm_runner.adapters.ciceroscm_ar7.resources import CiceroResources
from openscm_runner.adapters.ciceroscm_ar7.scenario import (
    CiceroScenarioPolicy,
    _natural,
    prepare_scenario,
)
from openscm_runner.ar_scenarios.inputs import AR7_SCENARIO_EMISSIONS_VARIABLES

pytestmark = pytest.mark.ciceroscm
TEMPERATURE = "Surface Air Temperature Change"


@pytest.fixture
def scenario_setup(tmp_path):
    gaspam = tmp_path / "gaspam"
    gaspam.write_text(
        "GAS\tEM_UNIT\tCONC_UNIT\nCO2\tPg_C\tppm\nCH4\tTg\tppb\nN2O\tTg_N\tppb\n",
        encoding="ascii",
    )
    posterior = tmp_path / "posterior"
    posterior.write_text(json.dumps([{"Index": "member"}]), encoding="ascii")
    variables = [
        "Emissions|CO2|Fossil",
        "Emissions|CO2|Biosphere",
        "Emissions|CH4",
        "Emissions|N2O",
    ]
    units = ["PgC / yr", "PgC / yr", "TgCH4 / yr", "TgN2ON / yr"]
    history = tmp_path / "history.csv"
    metadata = pd.DataFrame(
        {
            "model": ["history"] * 4,
            "scenario": ["historical"] * 4,
            "region": ["World"] * 4,
            "variable": variables,
            "unit": units,
        }
    )
    pd.concat(
        [metadata, pd.DataFrame(1.0, index=range(4), columns=range(1750, 2024))],
        axis=1,
    ).to_csv(history, index=False)
    concentrations = tmp_path / "concentrations.csv"
    concentration_metadata = pd.DataFrame(
        {
            "Scenario": ["historical"] * 3,
            "Region": ["World"] * 3,
            "Variable": [f"Atmospheric Concentrations|{gas}" for gas in ("CO2", "CH4", "N2O")],
            "Unit": ["ppm", "ppb", "ppb"],
        }
    )
    pd.concat(
        [
            concentration_metadata,
            pd.DataFrame(280.0, index=range(3), columns=range(1750, 2024)),
        ],
        axis=1,
    ).to_csv(concentrations, index=False)
    natural_ch4 = tmp_path / "natural-ch4"
    natural_n2o = tmp_path / "natural-n2o"
    natural_ch4.write_text("1.0\n" * 276, encoding="ascii")
    natural_n2o.write_text("2.0\n" * 276, encoding="ascii")
    forcing = tmp_path / "forcing.csv"
    pd.DataFrame(
        [
            {
                "Scenario": "historical",
                "Region": "World",
                "Variable": f"Effective Radiative Forcing|Natural|{component}",
                "Unit": "W/m^2",
                **{str(year): scale * (year - 1748) / 1024 for year in range(1750, 2026)},
            }
            for component, scale in (("Solar", 1), ("Volcanic", -2))
        ]
    ).to_csv(forcing, index=False)
    resources = CiceroResources(
        posterior, gaspam, history, concentrations, natural_ch4, natural_n2o, forcing
    )
    policy = CiceroScenarioPolicy(
        history_selection={"scenario": "historical"},
        concentration_selection={"Scenario": "historical"},
        boundary_tolerances={gas: (0.0, 0.0) for gas in ("CO2", "CO2_lu", "CH4", "N2O")},
        boundary_owner="history",
        emissions_start_year=1850,
        natural_emissions_start_year=1750,
    )
    index = pd.MultiIndex.from_tuples(
        [(variable, unit, "World") for variable, unit in zip(variables, units, strict=True)],
        names=["variable", "unit", "region"],
    )
    scenario = pd.DataFrame(1.0, index=index, columns=[2023, 2024, 2025])
    return resources, policy, scenario


def test_preparation_splices_once_and_supplies_native_inputs(scenario_setup):
    resources, policy, scenario = scenario_setup
    before = scenario.copy(deep=True)
    result = prepare_scenario(scenario, resources, policy, scenname="test")
    emissions = result["emissions_data"]
    assert list(emissions.index) == list(range(1750, 2026))
    assert emissions.columns.tolist() == ["CO2_FF", "CO2_AFOLU", "CH4", "N2O"]
    assert result["rf_sun_data"].shape == (276,)
    assert result["rf_volc_data"].shape == (276, 1)
    assert result["rf_luc_data"][[0, 273, 274]].tolist() == pytest.approx(
        [0.0, -0.11, -0.11 * 274 / 273]
    )
    assert result["nat_ch4_data"]["CH4"].tolist() == [1.0] * 276
    assert result["nat_n2o_data"]["N2O"].tolist() == [2.0] * 276
    assert result["concentrations_data"].columns.tolist() == ["CO2", "CH4", "N2O"]
    assert result["emstart"] == 1850
    assert result["sunvolc"] == 1
    assert result["scenname"] == "test"
    assert_frame_equal(scenario, before)


@pytest.mark.parametrize("owner", ["history", "scenario"])
def test_boundary_owner_keeps_land_use_reference_historical(scenario_setup, owner):
    resources, policy, scenario = scenario_setup
    scenario.loc[
        scenario.index.get_level_values("variable") == "Emissions|CO2|Biosphere", 2023
    ] = 1.05
    tolerances = dict(policy.boundary_tolerances)
    tolerances["CO2_lu"] = (0.1, 0.0)
    policy = replace(policy, boundary_owner=owner, boundary_tolerances=tolerances)
    result = prepare_scenario(scenario, resources, policy, scenname="test")
    assert result["emissions_data"].loc[2023, "CO2_AFOLU"] == (
        1.0 if owner == "history" else 1.05
    )
    assert result["rf_luc_data"][[273, 274]].tolist() == pytest.approx(
        [-0.11, -0.11 * 274 / 273]
    )


def test_boundary_comparison_converts_units_and_applies_relative_tolerance(
    scenario_setup,
):
    resources, policy, scenario = scenario_setup
    metadata = scenario.index.to_frame(index=False)
    methane = metadata["variable"] == "Emissions|CH4"
    metadata.loc[methane, "unit"] = "MtCH4 / yr"
    scenario.index = pd.MultiIndex.from_frame(metadata)
    scenario.loc[scenario.index.get_level_values("variable") == "Emissions|CH4", 2023] = 1.05
    tolerances = dict(policy.boundary_tolerances)
    tolerances["CH4"] = (0.0, 0.1)
    policy = replace(policy, boundary_owner="scenario", boundary_tolerances=tolerances)
    result = prepare_scenario(scenario, resources, policy, scenname="test")
    assert result["emissions_data"].loc[2023, "CH4"] == pytest.approx(1.05)


def test_history_accepts_empty_future_columns_and_total_co2(scenario_setup):
    resources, policy, scenario = scenario_setup
    history = pd.read_csv(resources.historical_emissions)
    total = history.iloc[[0]].copy()
    total["variable"] = "Emissions|CO2"
    history = pd.concat([history, total], ignore_index=True)
    history = pd.concat(
        [history, pd.DataFrame(float("nan"), index=history.index, columns=["2024", "2025"])],
        axis=1,
    )
    history.to_csv(resources.historical_emissions, index=False)

    result = prepare_scenario(scenario, resources, policy, scenname="test")

    assert result["emissions_data"].loc[2023, "CO2_FF"] == pytest.approx(1.0)
    assert result["emissions_data"].loc[2023, "CO2_AFOLU"] == pytest.approx(1.0)


@pytest.mark.parametrize("variable", ["Emissions|CO2|Biosphere", "Emissions|CH4"])
def test_boundary_mismatch_is_rejected(scenario_setup, variable):
    resources, policy, scenario = scenario_setup
    scenario.loc[scenario.index.get_level_values("variable") == variable, 2023] = 1.1
    with pytest.raises(ValueError, match="Historical boundary mismatch"):
        prepare_scenario(scenario, resources, policy, scenname="test")


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        ("start", "start with the 2023 boundary"),
        ("history_years", "cover 1750-2023"),
        ("scenario_species", "same complete species"),
        ("both_species", "cover all gaspam components"),
        ("tolerances", "tolerances are required for every component"),
    ],
)
def test_preparation_rejects_incomplete_inputs(scenario_setup, problem, message):
    resources, policy, scenario = scenario_setup
    if problem == "start":
        scenario.columns = [2022, 2023, 2024]
    elif problem == "history_years":
        history = pd.read_csv(resources.historical_emissions).drop(columns="1750")
        history.to_csv(resources.historical_emissions, index=False)
    elif problem in ("scenario_species", "both_species"):
        scenario = scenario.loc[scenario.index.get_level_values("variable") != "Emissions|CH4"]
        if problem == "both_species":
            history = pd.read_csv(resources.historical_emissions)
            history = history.loc[history["variable"] != "Emissions|CH4"]
            history.to_csv(resources.historical_emissions, index=False)
    else:
        policy = replace(policy, boundary_tolerances={})
    with pytest.raises(ValueError, match=message):
        prepare_scenario(scenario, resources, policy, scenname="test")


def test_optional_components_follow_explicit_zero_fill(scenario_setup):
    resources, policy, scenario = scenario_setup
    with Path(resources.gaspam).open("a", encoding="ascii") as stream:
        stream.write("H-1202\tGg\tppt\nHCFC-123\tGg\tppt\n")
    policy = replace(
        policy,
        boundary_tolerances={
            **policy.boundary_tolerances,
            "H-1202": (0.0, 0.0),
            "HCFC-123": (0.0, 0.0),
        },
    )
    result = prepare_scenario(scenario, resources, policy, scenname="test")
    assert (result["emissions_data"][["H-1202", "HCFC-123"]] == 0).all().all()
    assert (result["concentrations_data"][["H-1202", "HCFC-123"]] == 0).all().all()


@pytest.mark.parametrize("problem", ["columns", "short", "nan"])
def test_natural_emissions_require_complete_finite_single_column(tmp_path, problem):
    path = tmp_path / "natural"
    contents = {"columns": "1,2\n1,2\n", "short": "1\n", "nan": "1\nNaN\n"}
    path.write_text(contents[problem], encoding="ascii")
    with pytest.raises(ValueError):
        _natural(path, "CH4", 1750, 1751)


def _adapter_configuration(resources, policy, **kwargs):
    expected = {name: entry["sha256"] for name, entry in resources.manifest().items()}
    return CiceroAdapterConfiguration(
        resources, policy, model_version="2.1.5", expected_resource_sha256=expected,
        **kwargs,
    )


def _fake_runner(resources, configurations, scenarios, variables, workers, executor=None):
    rows = []
    for scenario in reversed(scenarios):
        for configuration in reversed(configurations):
            for variable in reversed(variables):
                rows.append(
                    {
                        "scenario": scenario["scenname"],
                        "run_id": configuration["Index"],
                        "climate_model": "CICERO-SCM-PY",
                        "variable": variable,
                        "unit": "K",
                        "region": "World",
                        2023: 1.0,
                        2024: 2.0,
                        2025: 3.0,
                    }
                )
    return pd.DataFrame(rows)


def test_adapter_passes_configured_executor_to_native_runner(
    scenario_setup, fake_version_check
):
    resources, policy, scenario = scenario_setup
    executor = object()
    received = []

    def runner(*args):
        received.append(args[-1])
        return _fake_runner(*args)

    adapter = CiceroAR7ScenarioAdapter(
        _adapter_configuration(resources, policy, executor=executor), _runner=runner
    )
    (output,) = adapter((scenario,), output_specs=OutputSpecs((TEMPERATURE,)))

    assert output.all_succeeded
    assert received == [executor]


@pytest.fixture
def fake_version_check(monkeypatch):
    seen = []
    monkeypatch.setattr(cicero_ar_scenarios, "check_native_version", seen.append)
    return seen


def test_ar7_adapter_runs_through_public_runner_in_order(scenario_setup, fake_version_check):
    resources, policy, scenario = scenario_setup
    Path(resources.posterior).write_text(
        json.dumps([{"Index": "first"}, {"Index": "second"}]), encoding="utf-8"
    )
    metadata = scenario.index.to_frame(index=False)
    metadata["scenario"] = "caller-scenario"
    scenario.index = pd.MultiIndex.from_frame(metadata)
    before = scenario.copy(deep=True)
    calls = []

    def runner(*args):
        calls.append(args[4])
        result = _fake_runner(*args)
        args[1][0]["Index"] = "changed"
        return result

    adapter = CiceroAR7ScenarioAdapter(_adapter_configuration(resources, policy, n_workers=9), _runner=runner)
    results = run_ar7_scenarios(
        (scenario, scenario.copy()),
        adapters=(adapter,),
        output_specs=OutputSpecs((TEMPERATURE,)),
        run_checks=False,
    )
    results.raise_if_any_failed()
    outputs = results[0].outputs
    assert len(outputs) == 2
    for output in outputs:
        assert [member.ensemble_member for member in output.members] == ["first", "second"]
        assert output.as_df().index.get_level_values("scenario").unique().tolist() == [
            "caller-scenario"
        ]
    assert calls == [4]
    assert fake_version_check == ["2.1.5"]
    assert_frame_equal(scenario, before)
    assert resources.load_configurations()[0]["Index"] == "first"


def test_complete_ar7_input_runs_through_public_runner_with_checks(
    scenario_setup, fake_version_check
):
    resources, policy, _ = scenario_setup
    components = set(cicero_emissions._OPENSCM_VARIABLES)
    gas_rows = []
    units = {}
    for component in sorted(components - {"CO2_lu"}):
        emission_unit = (
            "Pg_C" if component == "CO2" else "Tg_N" if component in {"N2O", "NOx", "NH3"} else "Gg"
        )
        concentration_unit = {"CO2": "ppm", "CH4": "ppb", "N2O": "ppb"}.get(
            component, "X"
        )
        gas_rows.append(f"{component}\t{emission_unit}\t{concentration_unit}\n")
        units[component] = emission_unit
    units["CO2_lu"] = units["CO2"]
    Path(resources.gaspam).write_text(
        "GAS\tEM_UNIT\tCONC_UNIT\n" + "".join(gas_rows), encoding="ascii"
    )
    rows = []
    for variable in sorted(AR7_SCENARIO_EMISSIONS_VARIABLES):
        component = cicero_emissions._VARIABLE_TO_COMPONENT[
            cicero_emissions._normalise_emissions_variable(variable)
        ]
        rows.append((variable, cicero_emissions_unit(GasSpec(component, units[component])), "World"))
    index = pd.MultiIndex.from_tuples(rows, names=["variable", "unit", "region"])
    scenario = pd.DataFrame(1.0, index=index, columns=[2023, 2024, 2025])
    history = scenario.reset_index().drop(columns=[2023, 2024, 2025])
    history["scenario"] = "historical"
    history_years = pd.DataFrame(1.0, index=history.index, columns=range(1750, 2024))
    pd.concat([history, history_years], axis=1).to_csv(
        resources.historical_emissions, index=False
    )
    policy = replace(
        policy, boundary_tolerances={component: (0.0, 0.0) for component in components}
    )
    adapter = CiceroAR7ScenarioAdapter(_adapter_configuration(resources, policy), _runner=_fake_runner)
    results = run_ar7_scenarios(
        (scenario,), adapters=(adapter,), output_specs=OutputSpecs((TEMPERATURE,))
    )
    results.raise_if_any_failed()
    assert results[0].outputs[0].members[0].ensemble_member == "member"
    assert fake_version_check == ["2.1.5"]


def test_adapter_records_conversion_failure_for_only_the_affected_member(
    scenario_setup, fake_version_check
):
    resources, policy, scenario = scenario_setup
    Path(resources.posterior).write_text(
        json.dumps([{"Index": "first"}, {"Index": "second"}]), encoding="utf-8"
    )

    def runner(*args):
        result = _fake_runner(*args)
        result.loc[result["run_id"] == "first", "unit"] = "invalid"
        return result

    adapter = CiceroAR7ScenarioAdapter(_adapter_configuration(resources, policy), _runner=runner)
    (output,) = adapter((scenario,), output_specs=OutputSpecs((TEMPERATURE,)))
    assert not output.members[0].succeeded
    assert output.members[1].succeeded


def test_adapter_requires_expected_resource_hashes_and_model_version(scenario_setup):
    resources, policy, scenario = scenario_setup
    checksums = {name: entry["sha256"] for name, entry in resources.manifest().items()}
    without_hashes = CiceroAR7ScenarioAdapter(CiceroAdapterConfiguration(resources, policy))
    with pytest.raises(ValueError, match="checksums.*required"):
        without_hashes((scenario,), output_specs=OutputSpecs((TEMPERATURE,)))
    without_version = CiceroAR7ScenarioAdapter(
        CiceroAdapterConfiguration(resources, policy, expected_resource_sha256=checksums)
    )
    with pytest.raises(ValueError, match="model_version"):
        without_version((scenario,), output_specs=OutputSpecs((TEMPERATURE,)))


def test_adapter_rechecks_resources_even_when_checks_are_disabled(scenario_setup):
    resources, policy, scenario = scenario_setup
    adapter = CiceroAR7ScenarioAdapter(
        _adapter_configuration(resources, policy, run_checks=False), _runner=_fake_runner
    )
    Path(resources.natural_ch4).write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        adapter((scenario,), output_specs=OutputSpecs((TEMPERATURE,)))


def test_adapter_validates_configuration_type_and_policy(scenario_setup):
    resources, _, _ = scenario_setup
    with pytest.raises(TypeError, match="CiceroAdapterConfiguration"):
        CiceroAR7ScenarioAdapter(object())
    with pytest.raises(TypeError, match="CiceroScenarioPolicy"):
        CiceroAR7ScenarioAdapter(CiceroAdapterConfiguration(resources, object()))


def test_adapter_rejects_duplicate_string_member_ids(scenario_setup, fake_version_check):
    resources, policy, scenario = scenario_setup
    Path(resources.posterior).write_text('[{"Index": 1}, {"Index": "1"}]', encoding="utf-8")
    adapter = CiceroAR7ScenarioAdapter(_adapter_configuration(resources, policy), _runner=_fake_runner)
    with pytest.raises(ValueError, match="not unique"):
        adapter((scenario,), output_specs=OutputSpecs((TEMPERATURE,)))


def test_adapter_checks_output_requests_and_input_types(scenario_setup, fake_version_check):
    resources, policy, scenario = scenario_setup
    adapter = CiceroAR7ScenarioAdapter(_adapter_configuration(resources, policy), _runner=_fake_runner)
    with pytest.raises(ValueError, match="Unsupported output"):
        adapter((scenario,), output_specs=OutputSpecs(("unknown",)))
    with pytest.raises(TypeError, match="must be a tuple"):
        adapter([scenario], output_specs=OutputSpecs((TEMPERATURE,)))
    with pytest.raises(TypeError, match="pandas DataFrame"):
        adapter((None,), output_specs=OutputSpecs((TEMPERATURE,)))
    assert adapter((), output_specs=OutputSpecs((TEMPERATURE,))) == ()


def test_adapter_rejects_reserved_and_unnamed_metadata(scenario_setup, fake_version_check, monkeypatch):
    resources, policy, scenario = scenario_setup
    adapter = CiceroAR7ScenarioAdapter(_adapter_configuration(resources, policy), _runner=_fake_runner)
    reserved = scenario.copy()
    reserved.index.names = ["variable", "unit", "run_id"]
    with pytest.raises(ValueError, match="Reserved metadata"):
        adapter((reserved,), output_specs=OutputSpecs((TEMPERATURE,)))
    unnamed = scenario.copy()
    unnamed.index.names = ["variable", "unit", None]
    monkeypatch.setattr(cicero_ar_scenarios, "prepare_scenario", lambda *args, **kwargs: {})
    with pytest.raises(TypeError, match="non-empty strings"):
        adapter((unnamed,), output_specs=OutputSpecs((TEMPERATURE,)))


def test_adapter_can_skip_optional_output_checks(scenario_setup, fake_version_check):
    resources, policy, scenario = scenario_setup
    adapter = CiceroAR7ScenarioAdapter(
        _adapter_configuration(resources, policy, run_checks=False), _runner=_fake_runner
    )
    (output,) = adapter((scenario,), output_specs=OutputSpecs((TEMPERATURE,)))
    assert output.all_succeeded


def test_native_batch_error_propagates(scenario_setup, fake_version_check):
    resources, policy, scenario = scenario_setup

    def runner(*args):
        raise RuntimeError("native failure")

    adapter = CiceroAR7ScenarioAdapter(_adapter_configuration(resources, policy), _runner=runner)
    with pytest.raises(RuntimeError, match="native failure"):
        adapter((scenario,), output_specs=OutputSpecs((TEMPERATURE,)))