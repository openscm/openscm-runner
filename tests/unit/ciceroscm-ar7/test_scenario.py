from dataclasses import FrozenInstanceError

import pandas as pd
import pytest

from openscm_runner.adapters.ciceroscm_ar7 import scenario as cicero_scenario
from openscm_runner.adapters.ciceroscm_ar7.scenario import (
    CiceroScenarioPolicy,
    read_concentrations,
    read_emissions_csv,
)

pytestmark = pytest.mark.ciceroscm


def _policy_settings():
    return {
        "history_selection": {"scenario": "historical"},
        "concentration_selection": {"scenario": "historical"},
        "boundary_tolerances": {"CO2": (0.1, 0.01)},
        "boundary_owner": "history",
        "emissions_start_year": 1850,
        "natural_emissions_start_year": 1750,
    }


def test_policy_is_immutable_and_copies_input_mappings():
    settings = _policy_settings()
    policy = CiceroScenarioPolicy(**settings)
    settings["history_selection"]["scenario"] = "changed"
    settings["concentration_selection"]["scenario"] = "changed"
    settings["boundary_tolerances"]["CO2"] = (9, 9)
    assert policy.history_selection == {"scenario": "historical"}
    assert policy.concentration_selection == {"scenario": "historical"}
    assert policy.boundary_tolerances == {"CO2": (0.1, 0.01)}
    assert policy.land_use_albedo_erf == -0.11
    assert policy.irrigation_erf == 0.0
    with pytest.raises(TypeError):
        policy.history_selection["scenario"] = "changed"
    with pytest.raises(TypeError):
        policy.boundary_tolerances["CO2"] = (0, 0)
    with pytest.raises(FrozenInstanceError):
        policy.boundary_owner = "scenario"


@pytest.mark.parametrize(
    "selection_name", ["history_selection", "concentration_selection"]
)
@pytest.mark.parametrize(
    "selection", [{}, {1: "value"}, {"": "value"}, {"key": 1}, {"key": ""}]
)
def test_policy_requires_explicit_string_selectors(selection_name, selection):
    settings = _policy_settings()
    settings[selection_name] = selection
    with pytest.raises(ValueError, match="explicit string selectors"):
        CiceroScenarioPolicy(**settings)


@pytest.mark.parametrize("tolerances", [{1: (0, 0)}, {"": (0, 0)}, {"CO2": (0,)}])
def test_policy_rejects_invalid_tolerance_components_and_pairs(tolerances):
    settings = _policy_settings()
    settings["boundary_tolerances"] = tolerances
    with pytest.raises(ValueError, match="component or pair"):
        CiceroScenarioPolicy(**settings)


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), -1.0])
def test_policy_rejects_invalid_tolerance_values(value):
    settings = _policy_settings()
    settings["boundary_tolerances"] = {"CO2": (value, 0)}
    with pytest.raises(ValueError, match="finite and non-negative"):
        CiceroScenarioPolicy(**settings)


def test_policy_accepts_scenario_boundary_owner_and_zero_tolerances():
    settings = _policy_settings()
    settings["boundary_owner"] = "scenario"
    settings["boundary_tolerances"] = {"CO2": (0, 0)}
    policy = CiceroScenarioPolicy(**settings)
    assert policy.boundary_owner == "scenario"
    assert policy.boundary_tolerances["CO2"] == (0.0, 0.0)


def test_policy_rejects_unknown_boundary_owner():
    settings = _policy_settings()
    settings["boundary_owner"] = "other"
    with pytest.raises(ValueError, match="boundary_owner"):
        CiceroScenarioPolicy(**settings)


@pytest.mark.parametrize(
    "name", ["emissions_start_year", "natural_emissions_start_year"]
)
@pytest.mark.parametrize("value", [True, 1850.0])
def test_policy_requires_integer_years(name, value):
    settings = _policy_settings()
    settings[name] = value
    with pytest.raises(TypeError, match="must be an integer"):
        CiceroScenarioPolicy(**settings)


@pytest.mark.parametrize("year", [1750, 2024])
def test_policy_rejects_out_of_range_emissions_start_year(year):
    settings = _policy_settings()
    settings["emissions_start_year"] = year
    with pytest.raises(ValueError, match="1751-2023"):
        CiceroScenarioPolicy(**settings)


def test_policy_requires_natural_emissions_from_1750():
    settings = _policy_settings()
    settings["natural_emissions_start_year"] = 1751
    with pytest.raises(ValueError, match="begin by 1750"):
        CiceroScenarioPolicy(**settings)


def test_inventory_source_models_are_not_scenario_metadata(tmp_path):
    path = tmp_path / "history.csv"
    pd.DataFrame(
        {
            "model": ["carbon-inventory", "methane-inventory"],
            "scenario": ["historical", "historical"],
            "region": ["World", "World"],
            "variable": ["Emissions|CO2|Fossil", "Emissions|CH4"],
            "unit": ["PgC / yr", "TgCH4 / yr"],
            "2023": [1.0, 2.0],
        }
    ).to_csv(path, index=False)
    frame = read_emissions_csv(path, {"scenario": "historical"}, inventory=True)
    assert frame.index.names == ["region", "variable", "unit"]
    assert frame.columns.tolist() == [2023]
    assert frame.iloc[:, 0].tolist() == [1.0, 2.0]


@pytest.mark.parametrize("inventory", [False, True])
def test_gross_co2_filter_preserves_appropriate_metadata(tmp_path, inventory):
    path = tmp_path / "emissions.csv"
    pd.DataFrame(
        {
            "model": ["model"] * 4,
            "scenario": ["historical"] * 4,
            "region": ["World"] * 4,
            "variable": [
                "Emissions|CO2|Fossil",
                "Emissions|CO2",
                "Emissions|CO2|Gross Positive Emissions",
                "Emissions|CO2|Gross Removals",
            ],
            "unit": ["PgC / yr"] * 4,
            "2023": [1.0, 2.0, 3.0, 4.0],
        }
    ).to_csv(path, index=False)
    before = path.read_bytes()
    frame = read_emissions_csv(
        path, {"scenario": "historical"}, inventory=inventory, exclude_gross_co2=True
    )
    expected = ["Emissions|CO2|Fossil"]
    if not inventory:
        expected.append("Emissions|CO2")
    assert frame.index.get_level_values("variable").tolist() == expected
    assert ("model" in frame.index.names) is not inventory
    assert path.read_bytes() == before


@pytest.mark.parametrize("prefix", ["", "Emissions|"])
def test_explicit_variable_mapping_and_midyear_offset(tmp_path, prefix):
    path = tmp_path / "future.csv"
    pd.DataFrame(
        {
            "model": ["scenario-model"],
            "scenario": ["L"],
            "region": ["World"],
            "variable": ["CO2 FFI"],
            "unit": ["PgC / yr"],
            "2023.5": [1.0],
            "2024.5": [2.0],
        }
    ).to_csv(path, index=False)
    with pytest.raises(ValueError, match="does not match offset"):
        read_emissions_csv(path, {"scenario": "L"})
    frame = read_emissions_csv(
        path,
        {"scenario": "L"},
        year_offset=0.5,
        variable_prefix=prefix,
        variable_mapping={"CO2 FFI": "CO2|Fossil"},
    )
    assert frame.index.get_level_values("variable").tolist() == [prefix + "CO2|Fossil"]
    assert frame.columns.tolist() == [2023, 2024]
    assert frame.iloc[0].tolist() == [1.0, 2.0]
    assert "model" in frame.index.names


def test_prefix_rejects_already_prefixed_variables(tmp_path):
    path = tmp_path / "emissions.csv"
    pd.DataFrame({"variable": ["Emissions|CH4"], "2023": [1.0]}).to_csv(
        path, index=False
    )
    with pytest.raises(ValueError, match="already prefixed"):
        read_emissions_csv(path, {}, variable_prefix="Emissions|")


@pytest.mark.parametrize("problem", ["missing_column", "no_match"])
def test_csv_selection_rejects_invalid_selectors(tmp_path, problem):
    path = tmp_path / "emissions.csv"
    pd.DataFrame({"scenario": ["historical"], "2023": [1.0]}).to_csv(path, index=False)
    selection = {"missing": "x"} if problem == "missing_column" else {"scenario": "x"}
    with pytest.raises(ValueError):
        read_emissions_csv(path, selection)


@pytest.mark.parametrize("problem", ["missing", "multiple", "empty", "numeric"])
def test_inventory_rejects_invalid_variable_column(tmp_path, problem):
    path = tmp_path / "emissions.csv"
    data = {"variable": ["Emissions|CH4"], "2023": [1.0]}
    if problem == "missing":
        data.pop("variable")
    elif problem == "multiple":
        data["Variable"] = ["Emissions|CH4"]
    elif problem == "empty":
        data["variable"] = [None]
    else:
        data["variable"] = [1]
    pd.DataFrame(data).to_csv(path, index=False)
    with pytest.raises(ValueError, match="variable"):
        read_emissions_csv(path, {}, inventory=True)


@pytest.mark.parametrize("columns", [["name"], ["2023", "2025"], ["2024", "2023"]])
def test_emissions_csv_requires_increasing_consecutive_years(tmp_path, columns):
    path = tmp_path / "emissions.csv"
    frame = pd.DataFrame(
        {"variable": ["Emissions|CH4"], **{col: [1.0] for col in columns}}
    )
    frame.to_csv(path, index=False)
    with pytest.raises(ValueError, match="increasing and consecutive"):
        read_emissions_csv(path, {})


def test_emissions_csv_rejects_nonfinite_year(tmp_path):
    path = tmp_path / "emissions.csv"
    pd.DataFrame({"variable": ["Emissions|CH4"], "9" * 400: [1.0]}).to_csv(
        path, index=False
    )
    with pytest.raises(ValueError, match="does not match offset"):
        read_emissions_csv(path, {})


def test_csv_reader_rejects_duplicate_columns(monkeypatch):
    frame = pd.DataFrame([[1, 2]], columns=["duplicate", "duplicate"])
    monkeypatch.setattr(cicero_scenario.pd, "read_csv", lambda path: frame)
    with pytest.raises(ValueError, match="Duplicate CSV columns"):
        read_emissions_csv("unused", {})


def test_emissions_csv_rejects_nonstring_columns(monkeypatch):
    frame = pd.DataFrame({"variable": ["Emissions|CH4"], 2023: [1.0]})
    monkeypatch.setattr(cicero_scenario.pd, "read_csv", lambda path: frame)
    with pytest.raises(TypeError, match="column names must be strings"):
        read_emissions_csv("unused", {})


@pytest.fixture
def concentration_resources(tmp_path):
    gaspam = tmp_path / "gaspam.txt"
    gaspam.write_text(
        "GAS\tCONC_UNIT\nCO2\tppm\nCH4\tppb\nN2O\tppb\n"
        "CFC-11\tppt\nHCFC-123\tppt\nH-1202\tppt\n",
        encoding="ascii",
    )
    path = tmp_path / "concentrations.csv"
    pd.DataFrame(
        {
            "Scenario": ["historical"] * 5,
            "Region": ["World"] * 5,
            "Variable": [
                "Atmospheric Concentrations|CO2",
                "Atmospheric Concentrations|CH4",
                "Atmospheric Concentrations|N2O",
                "Atmospheric Concentrations|CFC11",
                "Atmospheric Concentrations|Unknown",
            ],
            "Unit": ["ppm", "ppm", "ppt", "ppt", "ppt"],
            "1750": [280.0, 0.7, 270000.0, 1.0, 42.0],
            "1751": [281.0, 0.8, 271000.0, 2.0, 42.0],
        }
    ).to_csv(path, index=False)
    return path, gaspam


def test_historical_concentrations_translate_units_and_fill_only_optional_species(
    concentration_resources,
):
    path, gaspam = concentration_resources
    before = path.read_bytes()
    result = read_concentrations(path, gaspam, {"Scenario": "historical"}, [1750, 1751])
    assert result.index.tolist() == [1750, 1751]
    assert result["CO2"].tolist() == pytest.approx([280.0, 281.0])
    assert result["CH4"].tolist() == pytest.approx([700.0, 800.0])
    assert result["N2O"].tolist() == pytest.approx([270.0, 271.0])
    assert result["CFC-11"].tolist() == pytest.approx([1.0, 2.0])
    assert result["H-1202"].tolist() == [0.0, 0.0]
    assert result["HCFC-123"].tolist() == [0.0, 0.0]
    assert "Unknown" not in result.columns
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "problem",
    ["missing_column", "region", "year", "variable", "unit", "missing", "duplicate", "nan"],
)
def test_historical_concentrations_reject_invalid_data(concentration_resources, problem):
    path, gaspam = concentration_resources
    frame = pd.read_csv(path)
    if problem == "missing_column":
        frame = frame.drop(columns="Unit")
    elif problem == "region":
        frame.loc[0, "Region"] = "Europe"
    elif problem == "year":
        frame = frame.drop(columns="1751")
    elif problem == "variable":
        frame.loc[0, "Variable"] = "CO2"
    elif problem == "unit":
        frame.loc[0, "Unit"] = "percent"
    elif problem == "missing":
        frame = frame.iloc[1:]
    elif problem == "duplicate":
        frame = pd.concat([frame, frame.iloc[:1]], ignore_index=True)
    elif problem == "nan":
        frame.loc[0, "1750"] = float("nan")
    frame.to_csv(path, index=False)
    with pytest.raises(ValueError):
        read_concentrations(path, gaspam, {"Scenario": "historical"}, [1750, 1751])


@pytest.mark.parametrize("value", [3.0, float("nan")])
def test_provided_optional_concentrations_are_not_replaced(concentration_resources, value):
    path, gaspam = concentration_resources
    frame = pd.read_csv(path)
    row = frame.iloc[[0]].copy()
    row["Variable"] = "Atmospheric Concentrations|Halon1202"
    row["Unit"] = "ppt"
    row["1750"] = value
    row["1751"] = 4.0
    pd.concat([frame, row], ignore_index=True).to_csv(path, index=False)
    if pd.isna(value):
        with pytest.raises(ValueError, match="finite"):
            read_concentrations(path, gaspam, {"Scenario": "historical"}, [1750, 1751])
    else:
        result = read_concentrations(
            path, gaspam, {"Scenario": "historical"}, [1750, 1751]
        )
        assert result["H-1202"].tolist() == [3.0, 4.0]


@pytest.mark.parametrize("problem", ["duplicate", "missing_unit"])
def test_historical_concentrations_reject_invalid_gas_tables(
    concentration_resources, problem
):
    path, gaspam = concentration_resources
    if problem == "duplicate":
        with gaspam.open("a", encoding="ascii") as stream:
            stream.write("CO2\tppm\n")
    else:
        gaspam.write_text("GAS\tOTHER\nCO2\tppm\n", encoding="ascii")
    with pytest.raises(ValueError, match="unique components and CONC_UNIT"):
        read_concentrations(path, gaspam, {"Scenario": "historical"}, [1750, 1751])