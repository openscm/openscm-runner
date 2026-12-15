from __future__ import annotations

import hashlib
import importlib.util
from math import isfinite
from numbers import Integral
from pathlib import Path
import re

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

pytestmark = pytest.mark.ciceroscm

KEYS = ["climate_model", "run_id", "region", "variable", "unit"]
EARTH_AREA = 5.1e14
YEAR_IN_SECONDS = 365.0 * 86400
REFERENCE_HEAT_UPTAKE_TO_W_M2 = 1e21 / (EARTH_AREA * YEAR_IN_SECONDS)
TEMPERATURE = "Surface Air Temperature Change"


def normalize_annual_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalize year labels and values without changing output metadata."""
    years = []
    for label in frame.columns:
        if isinstance(label, Integral) and not isinstance(label, bool):
            year = int(label)
        elif isinstance(label, str) and re.fullmatch(r"\d+(?:\.0+)?", label):
            year = int(label.split(".")[0])
        else:
            raise ValueError(f"Invalid annual year label {label!r}")
        years.append(year)
    if len(set(years)) != len(years):
        raise ValueError("Duplicate annual year labels after normalization")
    result = frame.apply(pd.to_numeric, errors="raise").astype("float64")
    result.columns = pd.Index(years, dtype="int64", name=frame.columns.name)
    return result


def read_reference(
    path: Path,
    scenario: str,
    member_ids: tuple[str, ...],
    variables: tuple[str, ...],
    years: list[int],
) -> pd.DataFrame:
    """Read reference output by scenario, member ID and variable identity."""
    metadata = [*KEYS, "scenario", "model"]
    columns = [*metadata, *(str(year) for year in years)]
    parts = []
    for chunk in pd.read_csv(
        path, usecols=columns, dtype={"run_id": str}, chunksize=256
    ):
        selected = chunk.loc[
            (chunk["scenario"] == scenario)
            & chunk["run_id"].isin(member_ids)
            & chunk["variable"].isin(variables)
        ]
        if not selected.empty:
            parts.append(selected)
    if not parts:
        raise ValueError(f"No matching reference series in {path}")
    result = pd.concat(parts, ignore_index=True)
    if not (result["model"] == scenario).all():
        raise ValueError("Reference model metadata must match its native experiment")
    result = result.drop(columns=["model", "scenario"]).set_index(KEYS)
    result = normalize_annual_frame(result)
    heat_uptake = result.index.get_level_values("variable") == "Heat Uptake"
    if heat_uptake.any():
        result = result.copy()
        result.loc[heat_uptake] *= REFERENCE_HEAT_UPTAKE_TO_W_M2
        index = result.index.to_frame(index=False)
        index.loc[heat_uptake, "unit"] = "W/m^2"
        result.index = pd.MultiIndex.from_frame(index)
    return result


def compare_reference(
    actual: pd.DataFrame,
    expected: pd.DataFrame,
    member_ids: tuple[str, ...],
    variables: tuple[str, ...],
    years: list[int],
    tolerances: dict[str, dict[str, float]],
) -> None:
    """Check exact output identities and years, then per-variable tolerances."""
    actual = normalize_annual_frame(actual)
    expected = normalize_annual_frame(expected)
    if not actual.index.is_unique or not expected.index.is_unique:
        raise AssertionError("Duplicate reference or actual output identities")
    if list(actual.columns) != years or list(expected.columns) != years:
        raise AssertionError("Reference comparison must cover every requested year")
    expected_pairs = {(member, variable) for member in member_ids for variable in variables}
    for frame in (actual, expected):
        if list(frame.index.names) != KEYS:
            raise AssertionError("Unexpected output metadata levels")
        pairs = list(
            zip(
                frame.index.get_level_values("run_id"),
                frame.index.get_level_values("variable"),
                strict=True,
            )
        )
        if len(pairs) != len(expected_pairs) or set(pairs) != expected_pairs:
            raise AssertionError("Missing or unexpected member/variable output series")
        if not all(isfinite(value) for value in frame.to_numpy(dtype=float).flat):
            raise AssertionError("Non-finite reference or actual output")
        if set(frame.index.get_level_values("region")) != {"World"}:
            raise AssertionError("Unexpected output region")
        if set(frame.index.get_level_values("climate_model")) != {"CICERO-SCM-PY"}:
            raise AssertionError("Unexpected climate model")
    if set(actual.index) != set(expected.index):
        raise AssertionError("Reference and actual output metadata/units differ")
    if set(tolerances) != set(variables):
        raise ValueError("Supply explicit tolerances for exactly the requested variables")

    failures = []
    for variable in variables:
        tolerance = tolerances[variable]
        if set(tolerance) != {"atol", "rtol"} or any(
            isinstance(value, bool) or not isfinite(value) or value < 0
            for value in tolerance.values()
        ):
            raise ValueError(f"Invalid numerical tolerance for {variable}")
        observed = actual.xs(variable, level="variable").sort_index()
        reference = expected.xs(variable, level="variable").sort_index()
        try:
            assert_frame_equal(
                observed,
                reference,
                check_index_type=False,
                check_exact=False,
                atol=tolerance["atol"],
                rtol=tolerance["rtol"],
                obj=f"CICERO reference: {variable}",
            )
        except AssertionError as exc:
            differences = observed.sub(reference).abs()
            year = differences.max(axis="index").idxmax()
            member = differences[year].idxmax()
            failures.append(
                f"{exc}\nLargest absolute difference: {differences.at[member, year]:.12g} "
                f"in {year} for {member}; actual={observed.at[member, year]:.12g}, "
                f"expected={reference.at[member, year]:.12g}"
            )
    if failures:
        raise AssertionError("\n\n".join(failures))


def _actual_frame() -> pd.DataFrame:
    return pd.DataFrame(
        [[1.0, 2.0], [3.0, 4.0]],
        index=pd.MultiIndex.from_tuples(
            [
                ("CICERO-SCM-PY", member, "World", TEMPERATURE, "K")
                for member in ("member-b", "member-a")
            ],
            names=KEYS,
        ),
        columns=[2023, 2024],
    )


@pytest.mark.parametrize(
    "labels",
    [
        pd.Index([2023, 2024], dtype=object),
        pd.Index(["2023", "2024"]),
        pd.Index(["2023.0", "2024.0"]),
    ],
)
def test_annual_frame_normalization_preserves_metadata_and_input(labels):
    frame = _actual_frame().astype(str)
    frame.columns = labels
    before = frame.copy(deep=True)

    result = normalize_annual_frame(frame)

    pd.testing.assert_frame_equal(result, _actual_frame())
    pd.testing.assert_index_equal(result.index, frame.index, exact=True)
    pd.testing.assert_frame_equal(frame, before)


@pytest.mark.parametrize(
    "labels",
    [
        ["2023.5", "2024.5"],
        [True, 2024],
        ["year", "2024"],
        [2023, "2023.0"],
    ],
)
def test_annual_frame_normalization_rejects_bad_year_labels(labels):
    frame = _actual_frame()
    frame.columns = labels

    with pytest.raises(ValueError):
        normalize_annual_frame(frame)


def test_annual_frame_normalization_rejects_nonnumeric_values():
    frame = _actual_frame().astype(object)
    frame.iloc[0, 0] = "not-a-number"

    with pytest.raises(ValueError):
        normalize_annual_frame(frame)


def test_reference_csv_matches_member_ids_not_row_order(tmp_path):
    actual = _actual_frame()
    reference = actual.reset_index()
    reference["scenario"] = "scenario-L"
    reference["model"] = "scenario-L"
    path = tmp_path / "reference.csv"
    reference.iloc[::-1].to_csv(path, index=False)

    expected = read_reference(
        path, "scenario-L", ("member-b", "member-a"), (TEMPERATURE,), [2023, 2024]
    )
    compare_reference(
        actual,
        expected,
        ("member-b", "member-a"),
        (TEMPERATURE,),
        [2023, 2024],
        {TEMPERATURE: {"atol": 0.0, "rtol": 0.0}},
    )


@pytest.mark.parametrize("damage", ["none", "unit", "value"])
def test_reference_comparison_accepts_string_index_dtypes(damage):
    actual = _actual_frame()
    actual.index = actual.index.set_levels(
        actual.index.levels[0].astype(object), level="climate_model"
    )
    expected = actual.copy()
    index = expected.index.to_frame(index=False)
    index["climate_model"] = index["climate_model"].astype("string")
    if damage == "unit":
        index["unit"] = "degC"
    expected.index = pd.MultiIndex.from_frame(index)
    if damage == "value":
        expected.iloc[0, 0] += 0.001

    def compare():
        compare_reference(
            actual,
            expected,
            ("member-b", "member-a"),
            (TEMPERATURE,),
            [2023, 2024],
            {TEMPERATURE: {"atol": 0.0, "rtol": 0.0}},
        )

    if damage == "none":
        compare()
    else:
        with pytest.raises(AssertionError):
            compare()


def test_reference_heat_uptake_is_normalized_to_public_units(tmp_path):
    reference = pd.DataFrame(
        [
            {
                "climate_model": "CICERO-SCM-PY",
                "run_id": "member-a",
                "region": "World",
                "variable": "Heat Uptake",
                "unit": "ZJ / yr",
                "2023": 2.0,
                "scenario": "scenario-L",
                "model": "scenario-L",
            }
        ]
    )
    path = tmp_path / "reference.csv"
    reference.to_csv(path, index=False)

    result = read_reference(
        path, "scenario-L", ("member-a",), ("Heat Uptake",), [2023]
    )

    assert result.index.get_level_values("unit").tolist() == ["W/m^2"]
    assert result.iloc[0, 0] == pytest.approx(2.0 * REFERENCE_HEAT_UPTAKE_TO_W_M2)


@pytest.mark.parametrize("damage", ["missing", "duplicate", "nan", "unit", "value", "year"])
def test_reference_comparison_rejects_mismatches(damage):
    actual = _actual_frame()
    expected = actual.copy()
    if damage == "missing":
        expected = expected.iloc[:1]
    elif damage == "duplicate":
        expected = pd.concat([expected, expected.iloc[:1]])
    elif damage == "nan":
        expected.iloc[0, 0] = float("nan")
    elif damage == "unit":
        expected.index = expected.index.set_levels(["degC"], level="unit")
    elif damage == "value":
        expected.iloc[0, 0] += 0.001
    else:
        expected = expected.drop(columns=2024)

    with pytest.raises(AssertionError):
        compare_reference(
            actual,
            expected,
            ("member-b", "member-a"),
            (TEMPERATURE,),
            [2023, 2024],
            {TEMPERATURE: {"atol": 0.0001, "rtol": 0.0}},
        )


def test_reference_comparison_reports_largest_difference():
    actual = _actual_frame()
    expected = actual.copy()
    expected.iloc[0, 0] += 0.1
    expected.iloc[1, 1] += 0.5

    with pytest.raises(
        AssertionError, match=r"Largest absolute difference: 0.5 in 2024"
    ):
        compare_reference(
            actual,
            expected,
            ("member-b", "member-a"),
            (TEMPERATURE,),
            [2023, 2024],
            {TEMPERATURE: {"atol": 0.0, "rtol": 0.0}},
        )


_HERE = Path(__file__).parent
_TEST_DATA = _HERE.parents[1] / "test-data"
_REFERENCE = _HERE / "data" / "ar7-scenario" / "expected-output.csv"
_REFERENCE_SHA256 = "54800a2b9ffedc70cd725d2c20d223e0c43b6a7040dfa306f29a813eadc53f27"
_HISTORICAL_REFERENCE = _HERE / "data" / "ar7-historical" / "expected-output.csv"
_HISTORICAL_REFERENCE_SHA256 = (
    "c780248c6f4186fd5cdd175343028c6ec342a0d5436e08b437dab169e6a8a527"
)
_SCENARIO_SHA256 = {
    "L": "72796e4abd7a745d4eb18775fe60a0a9ccd44f31e7fc17515e3379a0a485a4eb",
    "H": "1edadf6a9cdab2cf5da23191e93f57dd8d656451f2bbe31f041a2290ea02f351",
}
_MEMBER = "_30_6927"
_YEARS = list(range(2023, 2501))
_HEAT_UPTAKE = "Heat Uptake"
_OCEAN_HEAT_CONTENT = "Heat Content|Ocean"
_HISTORY_SELECTION = {"Scenario": "historical", "Region": "World"}
_HISTORICAL_YEARS = list(range(1750, 2024))
_HISTORICAL_SCENARIO = "esm-allGHG-hist"


def test_diagnostic_selects_rcmip_historical_emissions(tmp_path):
    from openscm_runner.adapters.ciceroscm_ar7.scenario import read_emissions_csv

    path = tmp_path / "emissions.csv"
    pd.DataFrame(
        [
            {
                "Model": "source",
                "Scenario": scenario,
                "Region": "World",
                "Variable": "Emissions|CH4",
                "Unit": "Tg CH4/yr",
                "2023": value,
            }
            for scenario, value in (("historical", 1.0), ("other", 2.0))
        ]
    ).to_csv(path, index=False)

    result = read_emissions_csv(path, _HISTORY_SELECTION, inventory=True)

    assert result.index.get_level_values("variable").tolist() == ["Emissions|CH4"]
    assert result[2023].tolist() == [1.0]


def _load_acquisition_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load acquisition helper {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _verify_file(path: Path, expected: str) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != expected:
        raise ValueError(f"Acceptance input SHA-256 mismatch: {path}")


def _read_ar7_scenario(code: str) -> pd.DataFrame:
    scenario_path = _TEST_DATA / "ar7-scenarios" / f"ar7-{code.lower()}.csv"
    _verify_file(scenario_path, _SCENARIO_SHA256[code])
    scenario = pd.read_csv(scenario_path)
    scenario = scenario.set_index(["model", "scenario", "region", "variable", "unit"])
    scenario.columns = pd.Index([int(year) for year in scenario.columns])
    return scenario


@pytest.fixture(scope="module")
def diagnostic_configuration(request):
    if not request.config.getoption("--run-ciceroscm-ar7-diagnostic"):
        pytest.skip("Enable the provisional CICERO AR7 diagnostic explicitly")

    from openscm_runner.adapters.ciceroscm_ar7 import CiceroAdapterConfiguration
    from openscm_runner.adapters.ciceroscm_ar7.emissions import read_gaspam
    from openscm_runner.adapters.ciceroscm_ar7.resources import CiceroResources
    from openscm_runner.adapters.ciceroscm_ar7.running import check_native_version
    from openscm_runner.adapters.ciceroscm_ar7.scenario import CiceroScenarioPolicy

    check_native_version("2.1.5")
    calibration = _load_acquisition_module(
        "cicero_diagnostic_calibration", _HERE / "calibration.py"
    )
    rcmip = _load_acquisition_module(
        "cicero_diagnostic_rcmip", _TEST_DATA / "rcmip3" / "acquire.py"
    )
    cache = request.config.cache.mkdir("ciceroscm-ar7")
    shared = rcmip.acquire_rcmip3(cache)
    natural = (
        _HERE.parents[2]
        / "src"
        / "openscm_runner"
        / "adapters"
        / "ciceroscm_ar7"
        / "data"
    )
    resources = CiceroResources(
        posterior=calibration.acquire_posterior(cache),
        gaspam=calibration.acquire_gaspam(cache),
        historical_emissions=shared["emissions"],
        historical_concentrations=rcmip.acquire_scenariomip_concentrations(cache),
        natural_ch4=(
            natural / "natemis_CH4_ode_method_from_March2026_vupdate_2024_WMO_added_new.txt"
        ),
        natural_n2o=(
            natural / "natemis_N2O_ode_method_from_March2026_vupdate_2024_WMO_added_new.txt"
        ),
        natural_forcing=shared["forcing"],
    )
    expected_hashes = {
        "posterior": calibration.POSTERIOR_SHA256,
        "gaspam": calibration.GASPAM_SHA256,
        "historical_emissions": rcmip.MEMBERS["emissions"][1],
        "historical_concentrations": rcmip.SCENARIOMIP_SHA256,
        "natural_ch4": "cce7e8210ca06369f00ac49d0f58878c00cb36005aea26d12e0957b5dd8433ea",
        "natural_n2o": "d39c5a927a2d5bb08ce0fa794f8ef51c06a9c8bd593446359d765ecc3c361632",
        "natural_forcing": rcmip.MEMBERS["forcing"][1],
    }
    resources.verify_sha256(expected_hashes)
    policy = CiceroScenarioPolicy(
        history_selection=_HISTORY_SELECTION,
        concentration_selection={
            "Scenario": "scen7-M",
            "Region": "World",
            "Model": "IMAGE 3.4",
        },
        boundary_tolerances={
            component: (1e-12, 0.0) for component in read_gaspam(resources.gaspam)
        },
        boundary_owner="history",
        emissions_start_year=1850,
        natural_emissions_start_year=1750,
    )
    return CiceroAdapterConfiguration(
        resources,
        policy,
        expected_resource_sha256=expected_hashes,
        testing_only_n_members=1,
        n_workers=1,
        model_version="2.1.5",
    )


@pytest.fixture(scope="module", params=["L", "H"])
def diagnostic_output(request, diagnostic_configuration):
    from openscm_runner import OutputSpecs, run_ar7_scenarios
    from openscm_runner.adapters.ciceroscm_ar7 import CiceroAR7ScenarioAdapter

    code = request.param
    _verify_file(_REFERENCE, _REFERENCE_SHA256)
    scenario = _read_ar7_scenario(code)
    reference_variables = tuple(
        dict.fromkeys(pd.read_csv(_REFERENCE, usecols=["variable"])["variable"])
    )
    assert len(reference_variables) == 14 and _HEAT_UPTAKE in reference_variables
    member = diagnostic_configuration.resources.load_configurations(1)[0]["Index"]
    assert member == _MEMBER

    adapter = CiceroAR7ScenarioAdapter(diagnostic_configuration)
    result = run_ar7_scenarios(
        (scenario,),
        adapters=(adapter,),
        output_specs=OutputSpecs(reference_variables),
    )
    result.raise_if_any_failed()
    (output,) = result[0].outputs
    assert [member.ensemble_member for member in output.members] == [_MEMBER]
    actual = output.as_df(ensemble_member_level="run_id")
    for level in ("model", "scenario"):
        assert set(actual.index.get_level_values(level)) == set(
            scenario.index.get_level_values(level)
        )
    actual = actual.droplevel(["model", "scenario"]).reorder_levels(KEYS)
    return code, reference_variables, actual


def test_executor_ar7_diagnostic_matches_serial_distribution(diagnostic_configuration):
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor
    from dataclasses import replace

    from openscm_runner import OutputSpecs
    from openscm_runner.adapters.ciceroscm_ar7 import CiceroAR7ScenarioAdapter

    scenarios = (_read_ar7_scenario("L"), _read_ar7_scenario("H"))
    output_specs = OutputSpecs((TEMPERATURE,))
    serial_adapter = CiceroAR7ScenarioAdapter(diagnostic_configuration)
    serial_outputs = serial_adapter(scenarios, output_specs=output_specs)

    with ProcessPoolExecutor(
        max_workers=2, mp_context=multiprocessing.get_context("spawn")
    ) as executor:
        executor_configuration = replace(
            diagnostic_configuration, n_workers=2, executor=executor
        )
        executor_adapter = CiceroAR7ScenarioAdapter(executor_configuration)
        executor_outputs = executor_adapter(scenarios, output_specs=output_specs)
        assert executor.submit(pow, 2, 3).result() == 8

    assert len(executor_outputs) == len(serial_outputs) == 2
    for serial_output, executor_output in zip(
        serial_outputs, executor_outputs, strict=True
    ):
        assert serial_output.all_succeeded
        assert executor_output.all_succeeded
        assert [member.ensemble_member for member in executor_output.members] == [
            _MEMBER
        ]
        assert_frame_equal(serial_output.as_df(), executor_output.as_df())


@pytest.mark.parametrize("heat_uptake", [False, True], ids=["outputs", "heat-uptake"])
def test_native_ar7_diagnostic(diagnostic_output, heat_uptake):
    code, all_variables, actual = diagnostic_output
    variables = tuple(
        variable
        for variable in all_variables
        if (variable == _HEAT_UPTAKE) == heat_uptake
    )
    actual = actual.loc[actual.index.get_level_values("variable").isin(variables)]
    expected = read_reference(
        _REFERENCE, f"esm-allGHG-scen7-{code}", (_MEMBER,), variables, _YEARS
    )
    compare_reference(
        actual,
        expected,
        (_MEMBER,),
        variables,
        _YEARS,
        {variable: {"atol": 1e-6, "rtol": 1e-5} for variable in variables},
    )


def _historical_native_frame(native: pd.DataFrame) -> pd.DataFrame:
    from openscm_runner.adapters.ciceroscm_ar7.output import _NATIVE_HEAT_UPTAKE_TO_W_M2

    if not (native["model"] == _HISTORICAL_SCENARIO).all() or not (
        native["scenario"] == _HISTORICAL_SCENARIO
    ).all():
        raise ValueError("Unexpected native historical experiment metadata")
    frame = native.drop(columns=["model", "scenario"]).set_index(KEYS)
    frame = normalize_annual_frame(frame)
    heat = frame.index.get_level_values("variable") == _HEAT_UPTAKE
    if heat.any():
        if set(frame.index.get_level_values("unit")[heat]) != {"ZJ / yr"}:
            raise ValueError("Unexpected native historical heat uptake unit")
        frame.loc[heat] *= _NATIVE_HEAT_UPTAKE_TO_W_M2
        index = frame.index.to_frame(index=False)
        index.loc[heat, "unit"] = "W/m^2"
        frame.index = pd.MultiIndex.from_frame(index)
    return frame


def test_historical_native_frame_converts_heat_uptake():
    from openscm_runner.adapters.ciceroscm_ar7.output import _NATIVE_HEAT_UPTAKE_TO_W_M2

    native = pd.DataFrame(
        [
            {
                "climate_model": "CICERO-SCM-PY",
                "model": _HISTORICAL_SCENARIO,
                "run_id": _MEMBER,
                "scenario": _HISTORICAL_SCENARIO,
                "region": "World",
                "variable": _HEAT_UPTAKE,
                "unit": "ZJ / yr",
                2023: 2.0,
            }
        ]
    )

    result = _historical_native_frame(native)

    assert result.index.get_level_values("unit").tolist() == ["W/m^2"]
    assert result.loc[:, 2023].iloc[0] == pytest.approx(
        2.0 * _NATIVE_HEAT_UPTAKE_TO_W_M2
    )


def _historical_tolerances(variables: tuple[str, ...]) -> dict[str, dict[str, float]]:
    return {
        variable: {
            "atol": 2e-5 if variable == _OCEAN_HEAT_CONTENT else 1e-6,
            "rtol": 1e-5,
        }
        for variable in variables
    }


@pytest.mark.parametrize(
    ("variable", "difference", "accepted"),
    [
        (_OCEAN_HEAT_CONTENT, 1.5e-5, True),
        (_OCEAN_HEAT_CONTENT, 2.1e-5, False),
        (TEMPERATURE, 1.5e-5, False),
    ],
)
def test_historical_ocean_heat_content_tolerance(variable, difference, accepted):
    actual = _actual_frame() * 0.0
    if variable == _OCEAN_HEAT_CONTENT:
        actual.index = actual.index.set_levels([variable], level="variable")
        actual.index = actual.index.set_levels(["ZJ"], level="unit")
    expected = actual.copy()
    actual.iloc[0, 0] = difference

    def compare():
        compare_reference(
            actual,
            expected,
            ("member-b", "member-a"),
            (variable,),
            [2023, 2024],
            _historical_tolerances((variable,)),
        )

    if accepted:
        compare()
    else:
        with pytest.raises(AssertionError):
            compare()


@pytest.fixture(scope="module")
def diagnostic_historical_output(diagnostic_configuration):
    from openscm_runner.adapters.ciceroscm_ar7.running import run_native
    from openscm_runner.adapters.ciceroscm_ar7.scenario import (
        prepare_scenario,
        read_emissions_csv,
    )

    _verify_file(_HISTORICAL_REFERENCE, _HISTORICAL_REFERENCE_SHA256)
    _verify_file(_REFERENCE, _REFERENCE_SHA256)
    variables = tuple(
        dict.fromkeys(
            pd.read_csv(_HISTORICAL_REFERENCE, usecols=["variable"])["variable"]
        )
    )
    assert len(variables) == 19 and _HEAT_UPTAKE in variables
    resources = diagnostic_configuration.resources
    expected_hashes = diagnostic_configuration.expected_resource_sha256
    assert expected_hashes is not None
    resources.verify_sha256(expected_hashes)
    configurations = resources.load_configurations(1)
    assert configurations[0]["Index"] == _MEMBER
    boundary = read_emissions_csv(
        resources.historical_emissions,
        diagnostic_configuration.policy.history_selection,
        inventory=True,
    ).loc[:, [2023]]
    prepared = prepare_scenario(
        boundary,
        resources,
        diagnostic_configuration.policy,
        scenname=_HISTORICAL_SCENARIO,
    )
    native = run_native(resources, configurations, [prepared], variables, 1)
    return variables, _historical_native_frame(native)


@pytest.mark.parametrize("group", ["outputs", "aerosol-components", "heat-uptake"])
def test_native_historical_diagnostic(diagnostic_historical_output, group):
    all_variables, actual = diagnostic_historical_output
    scenario_variables = set(pd.read_csv(_REFERENCE, usecols=["variable"])["variable"])
    if group == "outputs":
        variables = tuple(
            variable
            for variable in all_variables
            if variable in scenario_variables and variable != _HEAT_UPTAKE
        )
    elif group == "aerosol-components":
        variables = tuple(
            variable for variable in all_variables if variable not in scenario_variables
        )
    else:
        variables = (_HEAT_UPTAKE,)
    expected_count = {"outputs": 13, "aerosol-components": 5, "heat-uptake": 1}[group]
    assert len(variables) == expected_count
    actual = actual.loc[actual.index.get_level_values("variable").isin(variables)]
    expected = read_reference(
        _HISTORICAL_REFERENCE,
        _HISTORICAL_SCENARIO,
        (_MEMBER,),
        variables,
        _HISTORICAL_YEARS,
    )
    compare_reference(
        actual,
        expected,
        (_MEMBER,),
        variables,
        _HISTORICAL_YEARS,
        _historical_tolerances(variables),
    )