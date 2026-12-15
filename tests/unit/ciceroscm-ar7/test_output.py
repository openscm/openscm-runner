import pandas as pd
import pytest

from openscm_runner.adapters.ciceroscm_ar7.output import OUTPUT_UNITS, translate_outputs
from openscm_runner.output_specs import STANDARD_OUTPUT_VARIABLES, OutputSpecs

pytestmark = pytest.mark.ciceroscm

TEMPERATURE = "Surface Air Temperature Change"
HEAT_UPTAKE = "Heat Uptake"


@pytest.fixture
def native_output():
    rows = []
    for scenario in ("scenario-1", "scenario-0"):
        for member in ("second", "first"):
            for variable in (HEAT_UPTAKE, TEMPERATURE):
                rows.append(
                    {
                        "scenario": scenario,
                        "run_id": member,
                        "variable": variable,
                        "region": "World",
                        "unit": "ZJ / yr" if variable == HEAT_UPTAKE else "K",
                        "climate_model": "CICERO-SCM-PY",
                        2022: 99.0,
                        2023: 1.0,
                        2024: 2.0,
                    }
                )
    return pd.DataFrame(rows)


def _inputs():
    return (pd.DataFrame(columns=[2023, 2024]), pd.DataFrame(columns=[2023, 2024]))


def test_output_variables_include_standard_names():
    assert set(STANDARD_OUTPUT_VARIABLES) <= set(OUTPUT_UNITS)


def test_translation_preserves_scenario_and_member_order_and_metadata(native_output):
    result = translate_outputs(
        native_output,
        _inputs(),
        [{"scenario": "first input"}, {"scenario": "second input"}],
        ("first", "second"),
        OutputSpecs((TEMPERATURE, HEAT_UPTAKE)),
    )
    assert len(result) == 2
    for position, output in enumerate(result):
        assert [member.ensemble_member for member in output.members] == ["first", "second"]
        assert output.all_succeeded
        frame = output.as_df()
        assert frame.columns.tolist() == [2023, 2024]
        assert frame.index.get_level_values("scenario").unique().tolist() == [
            ("first input", "second input")[position]
        ]
        assert frame.index.get_level_values("unit").tolist() == ["K", "W/m^2"] * 2
        heat = frame.xs(HEAT_UPTAKE, level="variable")
        assert heat.iloc[0].tolist() == pytest.approx(
            [1e21 / (5.1e14 * 365 * 86400), 2e21 / (5.1e14 * 365 * 86400)]
        )


@pytest.mark.parametrize("damage", ["missing_column", "duplicate_column", "unexpected"])
def test_malformed_native_batch_is_rejected(native_output, damage):
    if damage == "missing_column":
        native_output = native_output.drop(columns="unit")
    elif damage == "duplicate_column":
        native_output = pd.concat([native_output, native_output[["unit"]]], axis=1)
    else:
        native_output.loc[0, "scenario"] = "unexpected"
    with pytest.raises(ValueError):
        translate_outputs(
            native_output, _inputs(), [{}, {}], ("first", "second"),
            OutputSpecs((TEMPERATURE, HEAT_UPTAKE)),
        )


@pytest.mark.parametrize("damage", ["missing", "duplicate", "region", "model", "unit", "nan"])
def test_bad_native_member_is_recorded_without_losing_other_members(native_output, damage):
    selected = (native_output["scenario"] == "scenario-0") & (
        native_output["run_id"] == "first"
    ) & (native_output["variable"] == TEMPERATURE)
    if damage == "missing":
        native_output = native_output.loc[~selected]
    elif damage == "duplicate":
        native_output = pd.concat([native_output, native_output.loc[selected]])
    elif damage == "region":
        native_output.loc[selected, "region"] = "Europe"
    elif damage == "model":
        native_output.loc[selected, "climate_model"] = "other"
    elif damage == "unit":
        native_output.loc[selected, "unit"] = "degC"
    else:
        native_output.loc[selected, 2023] = float("nan")
    outputs = translate_outputs(
        native_output, _inputs(), [{}, {}], ("first", "second"),
        OutputSpecs((TEMPERATURE, HEAT_UPTAKE)),
    )
    assert not outputs[0].members[0].succeeded
    assert outputs[0].members[1].succeeded
    assert outputs[1].all_succeeded
    with pytest.raises(ValueError):
        _ = outputs[0].members[0].data


def test_missing_year_fails_each_affected_member(native_output):
    native_output = native_output.drop(columns=2024)
    outputs = translate_outputs(
        native_output, _inputs(), [{}, {}], ("first", "second"),
        OutputSpecs((TEMPERATURE, HEAT_UPTAKE)),
    )
    assert all(not output.all_succeeded for output in outputs)


def test_native_numeric_member_ids_are_preserved_as_strings(native_output):
    native_output = native_output.loc[native_output["run_id"] == "first"].copy()
    native_output["run_id"] = 42
    outputs = translate_outputs(
        native_output, _inputs(), [{}, {}], (42,), OutputSpecs((TEMPERATURE, HEAT_UPTAKE))
    )
    assert [member.ensemble_member for member in outputs[0].members] == ["42"]
    assert outputs[0].all_succeeded