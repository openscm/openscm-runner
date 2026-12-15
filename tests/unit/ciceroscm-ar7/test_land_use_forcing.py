from dataclasses import FrozenInstanceError

import pandas as pd
import pytest
from pandas.testing import assert_series_equal

from openscm_runner.adapters.ciceroscm_ar7.land_use_forcing import AFOLULandUseForcing

pytestmark = pytest.mark.ciceroscm


def test_history_initialisation_excludes_1750_sample() -> None:
    history = pd.Series(1.0, index=range(1750, 2024))
    original = history.copy(deep=True)
    helper = AFOLULandUseForcing.from_history(history)
    assert helper.cumulative_emissions_through_2023 == 273.0
    result = helper.calculate(history)
    assert result.iloc[0] == 0.0
    assert result.iloc[-1] == pytest.approx(-0.11)
    assert_series_equal(history, original)


def test_overlap_is_not_counted_twice_and_calls_are_independent() -> None:
    helper = AFOLULandUseForcing(100.0)
    emissions = pd.Series([25.0, 50.0, -200.0], index=[2023, 2024, 2025])
    original = emissions.copy(deep=True)
    expected = pd.Series(
        [-0.11, -0.165, 0.055],
        index=emissions.index,
        name="Effective Radiative Forcing|Land-use Albedo",
    )
    assert_series_equal(helper.calculate(emissions), expected)
    helper.calculate(pd.Series([100.0], index=[2024]))
    assert_series_equal(helper.calculate(emissions), expected)
    assert_series_equal(emissions, original)


def test_no_overlap_accumulates_first_scenario_year() -> None:
    helper = AFOLULandUseForcing(100.0)
    result = helper.calculate(pd.Series([50.0, -150.0], index=[2024, 2025]))
    assert result.tolist() == pytest.approx([-0.165, 0.0])


def test_initial_emissions_do_not_affect_reference_or_forcing() -> None:
    history = pd.Series(1.0, index=range(1750, 2024))
    changed = history.copy()
    changed.loc[1750] = 1234.0
    first = AFOLULandUseForcing.from_history(history)
    second = AFOLULandUseForcing.from_history(changed)
    assert first == second
    assert_series_equal(first.calculate(history), second.calculate(changed))


def test_nonzero_irrigation_and_custom_albedo_are_added() -> None:
    history = pd.Series(1.0, index=range(1750, 2024))
    helper = AFOLULandUseForcing.from_history(
        history, land_use_albedo_erf=-0.15, irrigation_erf=0.03
    )
    assert helper.calculate(history).iloc[-1] == pytest.approx(-0.12)
    scenario = pd.Series([99.0, 273.0], index=[2023, 2024])
    assert helper.calculate(scenario).tolist() == pytest.approx([-0.12, -0.24])


def test_zero_reference_after_subtracting_1750_is_rejected() -> None:
    history = pd.Series(0.0, index=range(1750, 2024))
    history.loc[1750] = 10.0
    with pytest.raises(ValueError, match="finite and non-zero"):
        AFOLULandUseForcing.from_history(history)


@pytest.mark.parametrize("parameter", ["land_use_albedo_erf", "irrigation_erf"])
@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_nonfinite_assessment_parameters(parameter, value) -> None:
    with pytest.raises(ValueError, match="finite"):
        AFOLULandUseForcing(100.0, **{parameter: value})


@pytest.mark.parametrize("parameter", ["land_use_albedo_erf", "irrigation_erf"])
@pytest.mark.parametrize("value", [True, "0.0", 1j])
def test_nonnumeric_assessment_parameters(parameter, value) -> None:
    with pytest.raises(TypeError, match="real number"):
        AFOLULandUseForcing(100.0, **{parameter: value})


def test_nonfinite_combined_assessment_erf() -> None:
    with pytest.raises(ValueError, match="Combined land-use"):
        AFOLULandUseForcing(100.0, land_use_albedo_erf=1e308, irrigation_erf=1e308)


def test_zero_combined_assessment_erf_is_allowed() -> None:
    helper = AFOLULandUseForcing(100.0, land_use_albedo_erf=-0.11, irrigation_erf=0.11)
    assert helper.calculate(pd.Series([50.0], index=[2024])).iloc[0] == 0.0


def test_consistent_unit_scaling_leaves_forcing_unchanged() -> None:
    scenario = pd.Series([10.0, -20.0], index=[2024, 2025])
    assert_series_equal(
        AFOLULandUseForcing(100.0).calculate(scenario),
        AFOLULandUseForcing(100_000.0).calculate(scenario * 1000),
    )


def test_historical_total_is_immutable() -> None:
    helper = AFOLULandUseForcing(100.0)
    with pytest.raises(FrozenInstanceError):
        helper.cumulative_emissions_through_2023 = 200.0


@pytest.mark.parametrize("total", [0.0, float("nan"), float("inf")])
def test_invalid_historical_totals(total: float) -> None:
    with pytest.raises(ValueError, match="finite and non-zero"):
        AFOLULandUseForcing(total)


@pytest.mark.parametrize("total", [True, "100", 1j])
def test_non_numeric_historical_totals(total) -> None:
    with pytest.raises(TypeError, match="real number"):
        AFOLULandUseForcing(total)


@pytest.mark.parametrize(
    "emissions",
    [
        pd.Series(dtype=float),
        pd.Series([1.0, 2.0], index=[2024, 2024]),
        pd.Series([1.0, 2.0], index=[2024, 2026]),
        pd.Series([1.0, 2.0], index=[2025, 2024]),
        pd.Series([float("nan")], index=[2024]),
        pd.Series([float("inf")], index=[2024]),
        pd.Series([1.0], index=[2025]),
    ],
)
def test_invalid_scenario_values_and_coverage(emissions) -> None:
    with pytest.raises(ValueError):
        AFOLULandUseForcing(100.0).calculate(emissions)


@pytest.mark.parametrize(
    "emissions",
    [
        pd.Series([1.0], index=["2024"]),
        pd.Series([1.0], index=[2024.0]),
        pd.Series([1.0], index=[True]),
        pd.Series(["1"], index=[2024]),
        pd.Series([True], index=[2024]),
    ],
)
def test_invalid_scenario_types(emissions) -> None:
    with pytest.raises(TypeError):
        AFOLULandUseForcing(100.0).calculate(emissions)


def test_emissions_must_be_a_series() -> None:
    with pytest.raises(TypeError, match="pandas Series"):
        AFOLULandUseForcing(100.0).calculate([1.0])


@pytest.mark.parametrize("years", [range(1751, 2024), range(1750, 2023)])
def test_history_requires_full_reference_period(years: range) -> None:
    with pytest.raises(ValueError, match="1750 through 2023"):
        AFOLULandUseForcing.from_history(pd.Series(1.0, index=years))


def test_cumulative_overflow_is_an_error() -> None:
    with pytest.raises(ValueError, match="Non-finite"):
        AFOLULandUseForcing(1e308).calculate(pd.Series([1e308], index=[2024]))


def test_forcing_overflow_is_an_error() -> None:
    with pytest.raises(ValueError, match="Non-finite"):
        AFOLULandUseForcing(1.0, land_use_albedo_erf=1e308).calculate(
            pd.Series([1.0], index=[2024])
        )