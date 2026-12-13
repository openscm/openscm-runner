"""Offline tests for CMIP7 AR7 scenario data generation."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from openscm_runner import (
    EnsembleMemberResult,
    OpenSCMRunnerOutput,
    OutputSpecs,
    run_ar7_scenarios,
)
from openscm_runner.ar_scenarios.inputs import AR7_SCENARIO_EMISSIONS_VARIABLES

SCRIPT = (
    Path(__file__).parents[1] / "test-data" / "ar7-scenarios" / "generate_data.py"
)
SPEC = importlib.util.spec_from_file_location("generate_ar7_scenario_data", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
generator = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = generator
SPEC.loader.exec_module(generator)

MARKER = generator.SCENARIOS["h"]


def source_frame(variables, years=(2022, 2023, 2024)) -> pd.DataFrame:
    """Create a source frame with the selected marker metadata."""
    index = pd.MultiIndex.from_tuples(
        [
            (
                MARKER.model,
                MARKER.scenario,
                "World",
                variable,
                f"unit-{variable}",
            )
            for variable in variables
        ],
        names=generator.INDEX_COLUMNS,
    )
    data = np.arange(1, len(variables) * len(years) + 1, dtype=float).reshape(
        len(variables), len(years)
    )
    return pd.DataFrame(data, index=index, columns=years)


def source_frames():
    """Create complete and split frames covering every AR7 variable."""
    complete_variables = sorted(
        AR7_SCENARIO_EMISSIONS_VARIABLES - generator.CO2_VARIABLES
    )
    complete = source_frame(complete_variables)
    split = source_frame(sorted(generator.CO2_VARIABLES))
    return complete, split


def test_generation_variable_set_matches_ar7_contract():
    assert generator.AR7_VARIABLES == AR7_SCENARIO_EMISSIONS_VARIABLES
    assert len(generator.AR7_VARIABLES) == 51


@pytest.mark.parametrize(
    ("name", "checksum"),
    [
        (
            "data--interim--complete-emissions.tar.gz",
            "37195a11f58b43064fc44f16b9b64783",
        ),
        (
            "data--interim--fossil-biosphere-split.tar.gz",
            "6a500f499d67615593b498ab34db05ef",
        ),
        (
            "data--interim--annual-means.tar.gz",
            "0826866de50553b71c7eebd8e78dab58",
        ),
    ],
)
def test_download_archive_uses_zenodo_api_and_checksum(
    monkeypatch, tmp_path, name, checksum
):
    calls = []

    def retrieve(url, **kwargs):
        calls.append((url, kwargs))
        return str(tmp_path / name)

    monkeypatch.setitem(
        sys.modules,
        "pooch",
        SimpleNamespace(retrieve=retrieve, HTTPDownloader=lambda **kwargs: kwargs),
    )

    path = generator.download_archive(name, tmp_path)

    assert path == tmp_path / name
    assert calls == [
        (
            f"https://zenodo.org/api/records/19243739/files/{name}/content",
            {
                "known_hash": f"md5:{checksum}",
                "fname": name,
                "path": tmp_path,
                "downloader": {"timeout": 60},
            },
        )
    ]


def test_build_ar7_scenario_selects_canonical_variables_and_years():
    complete, split = source_frames()

    result = generator.build_ar7_scenario(complete, split, MARKER)

    assert list(result.index.names) == generator.INDEX_COLUMNS
    assert set(result.index.get_level_values("variable")) == (
        AR7_SCENARIO_EMISSIONS_VARIABLES
    )
    assert set(result.index.get_level_values("region")) == {"World"}
    assert list(result.columns) == [2023, 2024]
    assert set(result.index.get_level_values("model")) == {MARKER.model}
    assert set(result.index.get_level_values("scenario")) == {MARKER.scenario}


def test_build_ar7_scenario_accepts_regionless_world_split():
    complete, split = source_frames()
    expected = generator.build_ar7_scenario(complete, split, MARKER)

    result = generator.build_ar7_scenario(
        complete, split.droplevel("region"), MARKER
    )

    pd.testing.assert_frame_equal(result, expected)


def test_build_ar7_scenario_requires_complete_source_region():
    complete, split = source_frames()

    with pytest.raises(ValueError, match="missing metadata columns.*region"):
        generator.build_ar7_scenario(complete.droplevel("region"), split, MARKER)


def test_build_ar7_scenario_rejects_non_world_split():
    complete, split = source_frames()
    split = split.rename(index={"World": "Other"}, level="region")

    with pytest.raises(ValueError, match="No World CMIP7 source rows"):
        generator.build_ar7_scenario(complete, split, MARKER)


def test_build_ar7_scenario_uses_split_only_for_co2():
    complete, split = source_frames()
    complete = pd.concat(
        [
            complete,
            source_frame(["Emissions|CO2|Fossil", "Emissions|CO2|Biosphere"]) * 100,
        ]
    )
    split.iloc[:, :] *= 10

    result = generator.build_ar7_scenario(complete, split, MARKER)

    co2 = result.xs("Emissions|CO2|Fossil", level="variable")
    expected = split.xs("Emissions|CO2|Fossil", level="variable").loc[:, [2023, 2024]]
    pd.testing.assert_frame_equal(co2, expected)
    assert result.index.get_level_values("variable").duplicated().sum() == 0


def test_build_ar7_scenario_rejects_missing_complete_variable():
    complete, split = source_frames()
    missing = next(iter(AR7_SCENARIO_EMISSIONS_VARIABLES - generator.CO2_VARIABLES))
    complete = complete.loc[complete.index.get_level_values("variable") != missing]

    with pytest.raises(ValueError, match="missing variables"):
        generator.build_ar7_scenario(complete, split, MARKER)


def test_build_ar7_scenario_rejects_missing_split_co2():
    complete, split = source_frames()
    split = split.iloc[:1]

    with pytest.raises(ValueError, match="Emissions\\|CO2"):
        generator.build_ar7_scenario(complete, split, MARKER)


def test_build_ar7_scenario_rejects_duplicate_requested_variables():
    complete, split = source_frames()
    complete = pd.concat([complete, complete.iloc[:1]])

    with pytest.raises(ValueError, match="Duplicate CMIP7 source variables"):
        generator.build_ar7_scenario(complete, split, MARKER)


def test_build_ar7_scenario_rejects_nonfinite_values():
    complete, split = source_frames()
    complete.iloc[0, -1] = np.nan

    with pytest.raises(ValueError, match="must be finite"):
        generator.build_ar7_scenario(complete, split, MARKER)


def test_generate_scenario_writes_atomic_csv(tmp_path):
    complete, split = source_frames()

    path = generator.generate_scenario("h", complete, split, tmp_path)

    assert path == tmp_path / "ar7-h.csv"
    assert not (tmp_path / "ar7-h.csv.tmp").exists()
    loaded = pd.read_csv(path).set_index(generator.INDEX_COLUMNS)
    loaded.columns = loaded.columns.astype(int)
    assert list(loaded.columns) == [2023, 2024]
    assert len(loaded) == 51


def concentration_frames():
    years = range(
        generator.CONCENTRATION_FIRST_YEAR, generator.CONCENTRATION_LAST_YEAR + 1
    )
    frames = {}
    for method, gases in generator.CONCENTRATION_METHODS.items():
        for gas in gases:
            scenarios = (
                ["all"]
                if method == "single-concentration-projection"
                else ["h", "l"]
            )
            index = pd.MultiIndex.from_tuples(
                [("ppt", scenario, gas) for scenario in scenarios],
                names=["unit", "scenario", "ghg"],
            )
            frames[(method, gas)] = pd.DataFrame(
                np.ones((len(scenarios), len(years))), index=index, columns=years
            )
    return frames


def test_build_concentrations_selects_production_and_shared_projections():
    frames = concentration_frames()
    frames[("gradient-aware-harmonisation", "co2")].loc[
        ("ppt", "h", "co2"), 2023
    ] = 2.0
    frames[("gradient-aware-harmonisation", "co2")].loc[
        ("ppt", "l", "co2"), 2023
    ] = 3.0

    result = generator.build_concentrations(frames, "h")

    assert len(result) == 44
    assert list(result.columns) == list(range(2022, 2501))
    co2 = ("h", "h", "World", "co2", "ppt", "gradient-aware-harmonisation")
    cfc11 = ("h", "all", "World", "cfc11", "ppt", "single-concentration-projection")
    hfc134a = ("h", "h", "World", "hfc134a", "ppt", "gradient-aware-harmonisation")
    assert result.loc[co2, 2023] == 2.0
    assert result.loc[cfc11, 2023] == 1.0
    assert result.loc[hfc134a, 2023] == 1.0


@pytest.mark.parametrize(
    "damage", ["missing_member", "missing_year", "duplicate", "nan", "alternative"]
)
def test_build_concentrations_rejects_bad_source_data(damage):
    frames = concentration_frames()
    key = ("gradient-aware-harmonisation", "co2")
    if damage == "missing_member":
        del frames[key]
    elif damage == "missing_year":
        frames[key] = frames[key].drop(columns=2023)
    elif damage == "duplicate":
        frames[key] = pd.concat([frames[key], frames[key].iloc[:1]])
    elif damage == "nan":
        frames[key].loc[("ppt", "h", "co2"), 2023] = np.nan
    else:
        frames[("one-box", "hfc134a")] = frames[
            ("gradient-aware-harmonisation", "hfc134a")
        ]

    with pytest.raises(ValueError):
        generator.build_concentrations(frames, "h")


def test_generate_concentrations_writes_csv(tmp_path):
    path = generator.generate_concentrations("h", concentration_frames(), tmp_path)

    assert path == tmp_path / "ar7-h-concentrations.csv"
    assert not (tmp_path / "ar7-h-concentrations.csv.tmp").exists()
    loaded = pd.read_csv(path)
    assert set(loaded["scenario"]) == {"h"}
    assert set(loaded["source_scenario"]) == {"h", "all"}
    assert set(loaded["region"]) == {"World"}
    assert len(loaded) == 44


@pytest.mark.parametrize("kind", ["emissions", "concentrations"])
def test_generated_scenarios_share_boundary_values(kind):
    reference = None
    for code in sorted(generator.SCENARIOS):
        suffix = "-concentrations" if kind == "concentrations" else ""
        path = SCRIPT.parent / f"ar7-{code}{suffix}.csv"
        frame = pd.read_csv(path)
        if kind == "concentrations":
            keys = ["ghg", "unit", "region"]
            years = ["2022", "2023"]
        else:
            keys = ["variable", "unit", "region"]
            years = ["2023"]
        boundary = frame.set_index(keys)[years].sort_index()
        assert boundary.index.is_unique
        assert np.isfinite(boundary.to_numpy(dtype=float)).all()
        if reference is None:
            reference = boundary
        else:
            pd.testing.assert_frame_equal(boundary, reference, check_exact=True)


@pytest.mark.parametrize("code", [None, *sorted(generator.SCENARIOS)])
def test_generated_scenario_is_accepted_by_public_ar7_runner(code):
    if code is None:
        complete, split = source_frames()
        scenario = generator.build_ar7_scenario(complete, split, MARKER)
    else:
        path = SCRIPT.parent / f"ar7-{code}.csv"
        scenario = pd.read_csv(path).set_index(generator.INDEX_COLUMNS)
        scenario.columns = scenario.columns.astype(int)

    class AcceptingAdapter:
        supported_output_variables = frozenset({"Surface Air Temperature Change"})

        def __call__(self, ar7_scenarios, *, output_specs):
            assert output_specs.output_variables == (
                "Surface Air Temperature Change",
            )
            return tuple(
                OpenSCMRunnerOutput(
                    (
                        EnsembleMemberResult.from_success(
                            "member-1",
                            pd.DataFrame(
                                [[0.0]],
                                index=pd.MultiIndex.from_tuples(
                                    [
                                        (
                                            "Surface Air Temperature Change",
                                            "World",
                                            "K",
                                        )
                                    ],
                                    names=["variable", "region", "unit"],
                                ),
                                columns=[2023],
                            ),
                        ),
                    )
                )
                for _ in ar7_scenarios
            )

    results = run_ar7_scenarios(
        (scenario,),
        adapters=(AcceptingAdapter(),),
        output_specs=OutputSpecs(("Surface Air Temperature Change",)),
    )

    assert results.all_succeeded
