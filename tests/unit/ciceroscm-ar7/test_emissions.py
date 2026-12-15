from types import SimpleNamespace

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from openscm_runner.adapters.ciceroscm_ar7 import emissions as cicero_emissions
from openscm_runner.adapters.ciceroscm_ar7.emissions import (
    GasSpec,
    cicero_emissions_unit,
    read_gaspam,
    translate_emissions,
)
from openscm_runner.ar_scenarios.inputs import AR7_SCENARIO_EMISSIONS_VARIABLES

pytestmark = pytest.mark.ciceroscm


def test_all_ar7_input_variables_have_a_native_component():
    for variable in AR7_SCENARIO_EMISSIONS_VARIABLES:
        normalised = cicero_emissions._normalise_emissions_variable(variable)
        assert normalised in cicero_emissions._VARIABLE_TO_COMPONENT


@pytest.mark.parametrize(
    ("variable", "component"),
    [
        ("Emissions|CO2|Fossil", "CO2"),
        ("Emissions|CO2|Energy and Industrial Processes", "CO2"),
        ("Emissions|CO2|Biosphere", "CO2_lu"),
        ("Emissions|CO2|AFOLU", "CO2_lu"),
        ("Emissions|NMVOC", "NMVOC"),
        ("Emissions|VOC", "NMVOC"),
        ("Emissions|SOx", "SO2"),
        ("Emissions|Sulfur", "SO2"),
        ("Emissions|CFC-11", "CFC-11"),
        ("Emissions|Halon-1211", "H-1211"),
        ("Emissions|HFC|HFC-43-10", "HFC4310mee"),
        ("Emissions|F-gases|HFC|HFC125", "HFC125"),
        ("Emissions|F-gases|PFC|C2F6", "C2F6"),
        ("Emissions|F-gases|SF6", "SF6"),
    ],
)
def test_species_aliases_map_to_expected_components(variable, component):
    normalised = cicero_emissions._normalise_emissions_variable(variable)
    assert cicero_emissions._VARIABLE_TO_COMPONENT[normalised] == component


@pytest.mark.parametrize(
    "variable",
    ["Emissions|CO2", "Emissions|HFC|CH4", "Emissions|F-gases|CO2|AFOLU"],
)
def test_arbitrary_species_hierarchies_are_not_silently_accepted(variable):
    normalised = cicero_emissions._normalise_emissions_variable(variable)
    assert normalised not in cicero_emissions._VARIABLE_TO_COMPONENT


def test_read_gaspam_and_native_unit_names(tmp_path):
    path = tmp_path / "gaspam.txt"
    path.write_text(
        "GAS\tEM_UNIT\tCONC_UNIT\n"
        "CO2\tPg_C\tppm\n"
        "CH4\tTg\tppb\n"
        "N2O\tTg_N\tppb\n"
        "H-1211\tGg\tppt\n"
        "unused\tX\t-\n"
        "\tGg\t-\n"
        "empty\t\t-\n",
        encoding="ascii",
    )

    gases = read_gaspam(path)

    assert set(gases) == {"CO2", "CO2_lu", "CH4", "N2O", "H-1211"}
    assert gases["CO2_lu"] == GasSpec("CO2_lu", "Pg_C")
    assert cicero_emissions_unit(gases["CO2_lu"]) == "PgC / yr"
    assert cicero_emissions_unit(gases["N2O"]) == "TgN2ON / yr"
    assert cicero_emissions_unit(gases["H-1211"]) == "GgHalon1211 / yr"


@pytest.mark.parametrize("number", ["1202", "1211", "1301", "2402"])
def test_halon_units_use_registered_species(number):
    assert cicero_emissions_unit(GasSpec(f"H-{number}", "Gg")) == (
        f"GgHalon{number} / yr"
    )


@pytest.mark.parametrize(
    ("component", "unit", "expected"),
    [
        ("CH4", "Tg", "TgCH4 / yr"),
        ("CFC-11", "Gg", "GgCFC11 / yr"),
        ("BMB_AEROS_BC", "Mt", "MtBC / yr"),
        ("N2O", "Gg", "GgN2O / yr"),
        ("CO2", "Pg_C", "PgC / yr"),
    ],
)
def test_native_unit_names(component, unit, expected):
    assert cicero_emissions_unit(GasSpec(component, unit)) == expected


@pytest.mark.parametrize("contents", ["", "GAS\nCO2\n", "EM_UNIT\nPg_C\n"])
def test_gaspam_requires_component_and_unit_columns(tmp_path, contents):
    path = tmp_path / "gaspam.txt"
    path.write_text(contents, encoding="ascii")
    with pytest.raises(ValueError, match="GAS and EM_UNIT"):
        read_gaspam(path)


def test_gaspam_rejects_duplicate_components(tmp_path):
    path = tmp_path / "gaspam.txt"
    path.write_text("GAS\tEM_UNIT\nCO2\tPg_C\nCO2\tPg_C\n", encoding="ascii")
    with pytest.raises(ValueError, match="Duplicate gaspam component"):
        read_gaspam(path)


def test_gaspam_requires_co2(tmp_path):
    path = tmp_path / "gaspam.txt"
    path.write_text("GAS\tEM_UNIT\nCH4\tTg\n", encoding="ascii")
    with pytest.raises(ValueError, match="missing the required CO2"):
        read_gaspam(path)


@pytest.fixture
def gaspam(tmp_path):
    path = tmp_path / "gaspam.txt"
    path.write_text(
        "GAS\tEM_UNIT\nCO2\tPg_C\nCH4\tTg\nN2O\tTg_N\n"
        "NOx\tMt_N\nNH3\tMt_N\nH-1211\tGg\n",
        encoding="ascii",
    )
    return path


def _frame(rows, years=(2020, 2021)):
    index = pd.MultiIndex.from_tuples(
        [(variable, unit, "World") for variable, unit in rows],
        names=["variable", "unit", "region"],
    )
    return pd.DataFrame([[1.0, 2.0] for _ in rows], index=index, columns=years)


@pytest.mark.parametrize(
    ("fossil", "biosphere"),
    [
        ("Emissions|CO2|Fossil", "Emissions|CO2|Biosphere"),
        ("Emissions|CO2|Energy and Industrial Processes", "Emissions|CO2|AFOLU"),
    ],
)
def test_translate_co2_emissions_preserves_values_and_input(gaspam, fossil, biosphere):
    emissions = _frame([(fossil, "PgC / yr"), (biosphere, "PgC / yr")])
    original = emissions.copy(deep=True)
    expected = pd.DataFrame(
        {"CO2": [1.0, 2.0], "CO2_lu": [1.0, 2.0]},
        index=pd.Index([2020, 2021], name="year"),
    )
    assert_frame_equal(translate_emissions(emissions, gaspam), expected)
    assert_frame_equal(emissions, original)


def test_translate_converts_halon_mass_and_species_units(gaspam):
    emissions = _frame([("Emissions|Halon1211", "MtHalon1211 / yr")])
    result = translate_emissions(emissions, gaspam)
    assert result["H-1211"].tolist() == pytest.approx([1000.0, 2000.0])


@pytest.mark.parametrize(
    ("variable", "unit", "component", "factor"),
    [
        ("Emissions|NOx", "Mt NO2 / yr", "NOx", 14 / 46),
        ("Emissions|NH3", "Mt NH3 / yr", "NH3", 14 / 17),
    ],
)
def test_translate_applies_nitrogen_conversion_contexts(
    gaspam, variable, unit, component, factor
):
    result = translate_emissions(_frame([(variable, unit)]), gaspam)
    assert result[component].tolist() == pytest.approx([factor, 2 * factor], rel=0.005)


@pytest.mark.parametrize("unit", ["TgCO2 / yr", "not_a_valid_unit"])
def test_translate_rejects_incompatible_or_undefined_units(gaspam, unit):
    with pytest.raises(ValueError, match="Cannot convert"):
        translate_emissions(_frame([("Emissions|CH4", unit)]), gaspam)


def test_translate_allows_constant_scenario_metadata(gaspam):
    emissions = _frame([("Emissions|CH4", "TgCH4 / yr")])
    metadata = emissions.index.to_frame(index=False)
    metadata["scenario"] = "example"
    emissions.index = pd.MultiIndex.from_frame(metadata)
    result = translate_emissions(emissions, gaspam)
    assert result["CH4"].tolist() == pytest.approx([1.0, 2.0])


@pytest.mark.parametrize(
    ("problem", "error", "message"),
    [
        ("not_dataframe", TypeError, "pandas DataFrame"),
        ("unnamed_level", TypeError, "non-empty strings"),
        ("duplicate_level", ValueError, "must be unique"),
        ("missing_level", ValueError, "missing levels"),
        ("empty", ValueError, "at least one series and year"),
        ("no_years", ValueError, "at least one series and year"),
        ("string_year", TypeError, "years? columns must be integers"),
        ("boolean_year", TypeError, "years? columns must be integers"),
        ("gap", ValueError, "consecutive"),
        ("metadata", ValueError, "must be constant"),
        ("region", ValueError, "region='World'"),
        ("variable_type", TypeError, "variables must be strings"),
        ("unknown", ValueError, "Unsupported CICERO"),
        ("absent", ValueError, "absent from gaspam"),
        ("duplicate", ValueError, "Duplicate emissions series"),
        ("unit_type", TypeError, "unit.*must be a string"),
        ("unit_empty", TypeError, "unit.*must be a string"),
        ("nan", ValueError, "must be finite"),
    ],
)
def test_translate_rejects_invalid_input(gaspam, problem, error, message):
    emissions = _frame([("Emissions|CH4", "TgCH4 / yr")])
    if problem == "not_dataframe":
        emissions = []
    elif problem == "unnamed_level":
        emissions.index.names = [None, "unit", "region"]
    elif problem == "duplicate_level":
        emissions.index.names = ["variable", "unit", "unit"]
    elif problem == "missing_level":
        emissions.index.names = ["variable", "unit", "other"]
    elif problem == "empty":
        emissions = emissions.iloc[:0]
    elif problem == "no_years":
        emissions = emissions.iloc[:, :0]
    elif problem == "string_year":
        emissions.columns = ["2020", "2021"]
    elif problem == "boolean_year":
        emissions.columns = [True, 2021]
    elif problem == "gap":
        emissions.columns = [2020, 2022]
    elif problem == "metadata":
        emissions = _frame(
            [("Emissions|CH4", "TgCH4 / yr"), ("Emissions|CO2|Fossil", "PgC / yr")]
        )
        metadata = emissions.index.to_frame(index=False)
        metadata["scenario"] = ["first", "second"]
        emissions.index = pd.MultiIndex.from_frame(metadata)
    elif problem == "region":
        emissions.index = emissions.index.set_levels(["Europe"], level="region")
    elif problem == "variable_type":
        emissions = _frame([(123, "TgCH4 / yr")])
    elif problem == "unknown":
        emissions = _frame([("Emissions|Unknown", "TgCH4 / yr")])
    elif problem == "absent":
        emissions = _frame([("Emissions|SF6", "GgSF6 / yr")])
    elif problem == "duplicate":
        emissions = _frame(
            [
                ("Emissions|CO2|Fossil", "PgC / yr"),
                ("Emissions|CO2|AFOLU", "PgC / yr"),
                ("Emissions|CO2|Energy and Industrial Processes", "PgC / yr"),
            ]
        )
    elif problem == "unit_type":
        emissions = _frame([("Emissions|CH4", 1)])
    elif problem == "unit_empty":
        emissions = _frame([("Emissions|CH4", "")])
    elif problem == "nan":
        emissions.iloc[0, 0] = float("nan")

    with pytest.raises(error, match=message):
        translate_emissions(emissions, gaspam)


def test_translate_rejects_nonfinite_conversion_factor(monkeypatch):
    class InfiniteQuantity:
        magnitude = float("inf")

        def __rmul__(self, value):
            return self

        def to(self, target):
            return self

    real_import = cicero_emissions.import_optional_dependency

    def fake_import(module, **kwargs):
        if module == "openscm_units":
            return SimpleNamespace(unit_registry=lambda unit: InfiniteQuantity())
        return real_import(module, **kwargs)

    monkeypatch.setattr(cicero_emissions, "import_optional_dependency", fake_import)
    with pytest.raises(ValueError, match="Non-finite unit conversion"):
        cicero_emissions._unit_conversion_factor("any", "any", "CH4")