"""
Unit tests of translating between our names and units and FaIR's
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from openscm_runner.adapters.fair_v2.naming import (
    GAS_TO_FAIR2,
    OUTPUT_VARIABLES,
    FaIROutput,
    _to_annual,
    from_fair_output,
    get_output_variables,
    to_fair_emissions,
)
from openscm_runner.ar_scenarios.inputs import AR7_SCENARIO_EMISSIONS_VARIABLES
from openscm_runner.output_specs import STANDARD_OUTPUT_VARIABLES

pint = pytest.importorskip("pint")
xr = pytest.importorskip("xarray")

# These are the FaIR v2 adapters' tests (see docs/development/testing.md)
pytestmark = pytest.mark.fair_v2

TEST_DATA_DIR = Path(__file__).parents[2] / "test-data"


def load_ar7_scenario() -> pd.DataFrame:
    """An AR7 scenario (the test AR6 scenario from 2023, without Halon1202)"""
    df = pd.read_csv(
        TEST_DATA_DIR / "ar6-scenarios" / "ar6-gcam-5-3-ngfs2-current-policies.csv"
    )
    df = df[df["variable"] != "Emissions|Halon1202"].set_index(
        ["model", "scenario", "region", "variable", "unit"]
    )
    df.columns = df.columns.astype(int)

    return df.loc[:, 2023:]


def test_gas_mapping_covers_exactly_the_ar7_emissions() -> None:
    assert {
        f"Emissions|{gas}" for gas in GAS_TO_FAIR2
    } == AR7_SCENARIO_EMISSIONS_VARIABLES


def test_to_fair_emissions() -> None:
    units = pytest.importorskip("fair.structure.units")
    scenario = load_ar7_scenario()

    res = to_fair_emissions(scenario)

    assert res.index.names == ["variable", "unit"]
    assert res.shape == (51, scenario.shape[1])
    for variable, unit in res.index:
        assert unit == units.desired_emissions_units[variable]

    # Mt CO2/yr in, Gt CO2/yr out
    np.testing.assert_allclose(
        res.loc[("CO2 FFI", "Gt CO2/yr")].to_numpy(),
        scenario.xs("Emissions|CO2|Fossil", level="variable").iloc[0].to_numpy()
        / 1000.0,
    )
    # Same quantity, spelt differently
    np.testing.assert_allclose(
        res.loc[("HFC-4310mee", "kt HFC4310mee/yr")].to_numpy(),
        scenario.xs("Emissions|HFC4310mee", level="variable").iloc[0].to_numpy(),
    )


def test_to_fair_emissions_unknown_variable() -> None:
    scenario = load_ar7_scenario().rename(index={"Emissions|CH4": "Emissions|Foo"})

    with pytest.raises(
        ValueError, match=re.escape("aren't supported for FaIR: ['Emissions|Foo'")
    ):
        to_fair_emissions(scenario)


def test_to_fair_emissions_incompatible_unit() -> None:
    # FaIR itself would convert this by the ratio of molecular weights
    scenario = load_ar7_scenario().rename(index={"Mt CO2/yr": "Mt CH4/yr"})

    with pytest.raises(pint.DimensionalityError):
        to_fair_emissions(scenario)


def test_standard_outputs_we_dont_provide() -> None:
    # FaIR can't provide blended temperature
    # or tropospheric and stratospheric ozone separately.
    # FaIR's ocean heat content is the whole Earth's, not the ocean's
    # (whether that counts as "Heat Content|Ocean" is an open question).
    # Which outputs every adapter must provide is decision A7.
    assert set(STANDARD_OUTPUT_VARIABLES) - set(OUTPUT_VARIABLES) == {
        "Surface Air Ocean Blended Temperature Change",
        "Heat Content|Ocean",
        *(v for v in STANDARD_OUTPUT_VARIABLES if "Ozone|" in v),
    }


def test_get_output_variables() -> None:
    res = get_output_variables(
        ["Effective Radiative Forcing"], supported=tuple(OUTPUT_VARIABLES)
    )

    assert res == {
        "Effective Radiative Forcing": OUTPUT_VARIABLES["Effective Radiative Forcing"]
    }


def test_get_output_variables_unsupported() -> None:
    with pytest.raises(ValueError, match="aren't supported by this adapter"):
        get_output_variables(["Foo"], supported=tuple(OUTPUT_VARIABLES))


def test_to_annual() -> None:
    values = pd.DataFrame([[1.0, 2.0, 3.0]], columns=[1750.0, 1751.0, 1752.0])

    res = _to_annual(values)

    # Year y is the value at timebound y, the last timebound is dropped
    pd.testing.assert_frame_equal(
        res, pd.DataFrame([[1.0, 2.0]], columns=pd.Index([1750, 1751]))
    )


def test_to_annual_not_whole_years() -> None:
    values = pd.DataFrame([[1.0, 2.0, 3.0]], columns=[1750.5, 1751.5, 1752.5])

    with pytest.raises(ValueError, match="Expected whole-year timebounds"):
        _to_annual(values)


TIMEBOUNDS = [1750.0, 1751.0, 1752.0, 1753.0]
SPECIES_TYPES = {"CO2": "co2", "CH4": "ch4", "Solar": "solar"}


def make_fake_fair() -> SimpleNamespace:
    """
    Something shaped like a `fair.FAIR` after `run`

    Two scenarios, two configs.
    Values encode where they come from, so the tests can check the selection.
    """
    coords = {
        "timebounds": TIMEBOUNDS,
        "scenario": ["a", "b"],
        "config": [10, 20],
    }
    shape = (4, 2, 2)
    base = np.arange(np.prod(shape), dtype=float).reshape(shape)
    specie = xr.DataArray(
        np.stack([base, 100 + base, 1000 + base], axis=-1),
        coords={**coords, "specie": list(SPECIES_TYPES)},
    )
    layer = xr.DataArray(
        np.stack([base, -base, -base], axis=-1), coords={**coords, "layer": [0, 1, 2]}
    )
    total = xr.DataArray(base + 0.5, coords=coords)

    return SimpleNamespace(
        temperature=layer,
        forcing=specie,
        concentration=specie,
        forcing_sum=total,
        toa_imbalance=total,
    )


def test_from_fair_output() -> None:
    fake = make_fake_fair()
    output_variables = {
        "Surface Air Temperature Change": FaIROutput(attribute="temperature", unit="K"),
        "Effective Radiative Forcing": FaIROutput(
            attribute="forcing_sum", unit="W/m^2"
        ),
        "Effective Radiative Forcing|Greenhouse Gases": FaIROutput(
            attribute="forcing", unit="W/m^2", types=("co2", "ch4")
        ),
    }

    res = from_fair_output(
        fake,
        scenario="b",
        output_variables=output_variables,
        species_types=SPECIES_TYPES,
        first_year=1751,
        last_year=1752,
        experiment_levels={"model": "m", "scenario": "s"},
    )

    assert res.index.names == [
        "model",
        "scenario",
        "variable",
        "region",
        "unit",
        "config",
    ]
    assert res.columns.tolist() == [1751, 1752]
    raw = fake.forcing_sum.sel(scenario="b")

    def get(variable: str, config: int) -> list[float]:
        return res.xs((variable, config), level=("variable", "config")).iloc[0].tolist()

    # Surface layer only
    assert get("Surface Air Temperature Change", 20) == (
        fake.temperature.sel(scenario="b", config=20, layer=0)
        .sel(timebounds=[1751.0, 1752.0])
        .values.tolist()
    )
    assert get("Effective Radiative Forcing", 10) == (
        raw.sel(config=10, timebounds=[1751.0, 1752.0]).values.tolist()
    )
    # The species of the types, summed
    assert get("Effective Radiative Forcing|Greenhouse Gases", 10) == (
        fake.forcing.sel(scenario="b", config=10, specie=["CO2", "CH4"])
        .sum("specie")
        .sel(timebounds=[1751.0, 1752.0])
        .values.tolist()
    )
    assert set(res.index.get_level_values("unit")) == {"K", "W/m^2"}


def test_from_fair_output_no_experiment_levels() -> None:
    res = from_fair_output(
        make_fake_fair(),
        scenario="a",
        output_variables={"Heat Uptake": OUTPUT_VARIABLES["Heat Uptake"]},
        species_types=SPECIES_TYPES,
        first_year=1750,
        last_year=1752,
        experiment_levels={},
    )

    assert res.index.names == ["variable", "region", "unit", "config"]
    assert res.columns.tolist() == [1750, 1751, 1752]


def test_from_fair_output_types_select_nothing() -> None:
    with pytest.raises(
        ValueError, match=re.escape("No FaIR species of types ('typo',)")
    ):
        from_fair_output(
            make_fake_fair(),
            scenario="a",
            output_variables={
                "x": FaIROutput(attribute="forcing", unit="W/m^2", types=("typo",))
            },
            species_types=SPECIES_TYPES,
            first_year=1750,
            last_year=1752,
            experiment_levels={},
        )


def test_from_fair_output_nan_species_isnt_dropped() -> None:
    fake = make_fake_fair()
    fake.forcing.loc[{"specie": "CH4", "config": 10, "timebounds": 1751.0}] = np.nan

    res = from_fair_output(
        fake,
        scenario="a",
        output_variables={
            "x": FaIROutput(attribute="forcing", unit="W/m^2", types=("co2", "ch4"))
        },
        species_types=SPECIES_TYPES,
        first_year=1750,
        last_year=1752,
        experiment_levels={},
    )

    # The sum is NaN where a species is, not the sum of the others
    values = res.xs(10, level="config").iloc[0]
    assert np.isnan(values[1751])
    assert np.isfinite(values[[1750, 1752]]).all()
    assert np.isfinite(res.xs(20, level="config").to_numpy()).all()
