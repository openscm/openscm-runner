from __future__ import annotations

import hashlib
import json
from dataclasses import FrozenInstanceError, fields
from pathlib import Path

import pytest

from openscm_runner.adapters.ciceroscm_ar7.configuration import CiceroAdapterConfiguration
from openscm_runner.adapters.ciceroscm_ar7.resources import CiceroResources

pytestmark = pytest.mark.ciceroscm


@pytest.fixture
def resources(tmp_path):
    paths = {}
    for field in fields(CiceroResources):
        path = tmp_path / field.name
        path.write_text("test resource\n", encoding="ascii")
        paths[field.name] = path
    paths["posterior"].write_text(
        json.dumps(
            [
                {"Index": "_second", "pamset_udm": {"lambda": 1.2}},
                {"Index": "_first", "pamset_udm": {"lambda": 0.8}},
            ]
        ),
        encoding="utf-8",
    )
    return CiceroResources(**paths)


def test_resources_resolve_paths_and_are_immutable(resources, tmp_path, monkeypatch):
    paths = {
        field.name: Path(getattr(resources, field.name)).name
        for field in fields(resources)
    }
    monkeypatch.chdir(tmp_path)
    relative = CiceroResources(**paths)
    assert relative == resources
    with pytest.raises(FrozenInstanceError):
        relative.posterior = tmp_path / "replacement"


@pytest.mark.parametrize("kind", ["missing", "directory"])
def test_unavailable_resource_is_not_replaced(resources, tmp_path, kind):
    paths = {field.name: getattr(resources, field.name) for field in fields(resources)}
    paths["natural_ch4"] = tmp_path if kind == "directory" else tmp_path / "missing"
    expected_error = IsADirectoryError if kind == "directory" else FileNotFoundError
    with pytest.raises(expected_error):
        CiceroResources(**paths)


def test_manifest_covers_every_resource_and_current_bytes(resources):
    Path(resources.natural_ch4).write_bytes(b"large" * 300_000)
    manifest = resources.manifest()
    assert set(manifest) == {field.name for field in fields(resources)}
    for name, entry in manifest.items():
        path = Path(getattr(resources, name))
        assert entry == {
            "path": str(path),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    Path(resources.natural_ch4).write_bytes(b"changed")
    assert resources.manifest()["natural_ch4"] != manifest["natural_ch4"]


def test_expected_resource_checksums_detect_identity_changes(resources):
    expected = {name: entry["sha256"] for name, entry in resources.manifest().items()}
    resources.verify_sha256(expected)
    Path(resources.natural_ch4).write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch.*natural_ch4"):
        resources.verify_sha256(expected)


def test_expected_resource_checksums_require_complete_manifest(resources):
    with pytest.raises(ValueError, match="cover every resource"):
        resources.verify_sha256({})
    with pytest.raises(ValueError, match="unknown"):
        resources.verify_sha256(
            {
                **{
                    name: entry["sha256"]
                    for name, entry in resources.manifest().items()
                },
                "other": "not-used",
            }
        )


def test_configuration_is_immutable_and_test_subset_is_explicit(resources):
    expected = {name: entry["sha256"] for name, entry in resources.manifest().items()}
    original = dict(expected)
    policy = object()
    configuration = CiceroAdapterConfiguration(
        resources,
        policy,
        expected_resource_sha256=expected,
        n_workers=2,
        run_checks=False,
        testing_only_n_members=1,
    )

    assert configuration.policy is policy
    assert configuration.testing_only_n_members == 1
    assert configuration.run_checks is False
    expected["posterior"] = "changed"
    assert configuration.expected_resource_sha256 == original
    with pytest.raises(TypeError):
        configuration.expected_resource_sha256["posterior"] = "changed"
    with pytest.raises(FrozenInstanceError):
        configuration.n_workers = 1


def test_configuration_allows_missing_checksums_at_construction(resources):
    configuration = CiceroAdapterConfiguration(resources, object())
    assert configuration.expected_resource_sha256 is None


def test_configuration_rejects_invalid_resources():
    with pytest.raises(TypeError, match="resources"):
        CiceroAdapterConfiguration(object(), object())


@pytest.mark.parametrize("model_version", ["", 1])
def test_configuration_rejects_invalid_model_version(resources, model_version):
    with pytest.raises(TypeError, match="model_version"):
        CiceroAdapterConfiguration(resources, object(), model_version=model_version)


@pytest.mark.parametrize("workers", [True, 0, -1, 1.5, "1"])
def test_configuration_rejects_invalid_workers(resources, workers):
    with pytest.raises((TypeError, ValueError), match="n_workers"):
        CiceroAdapterConfiguration(resources, object(), n_workers=workers)


@pytest.mark.parametrize("members", [True, 0, -1, 1.5, "1"])
def test_configuration_rejects_invalid_test_subset(resources, members):
    with pytest.raises((TypeError, ValueError), match="testing_only_n_members"):
        CiceroAdapterConfiguration(resources, object(), testing_only_n_members=members)


def test_configuration_rejects_nonboolean_run_checks(resources):
    with pytest.raises(TypeError, match="run_checks"):
        CiceroAdapterConfiguration(resources, object(), run_checks=1)


@pytest.mark.parametrize(
    "checksums",
    [
        {1: "a" * 64},
        {"": "a" * 64},
        {"posterior": 1},
        {"posterior": "not-a-checksum"},
        {"posterior": "z" * 64},
    ],
)
def test_configuration_rejects_invalid_checksum_syntax(resources, checksums):
    with pytest.raises(ValueError, match="hexadecimal SHA-256"):
        CiceroAdapterConfiguration(
            resources, object(), expected_resource_sha256=checksums
        )


@pytest.mark.parametrize("envelope", [False, True])
def test_native_layouts_and_prefix_keep_ids_and_order(resources, envelope):
    original = Path(resources.posterior).read_text(encoding="utf-8")
    payload = json.loads(original)
    if envelope:
        payload = {"meta_info": {"source": "synthetic"}, "configurations": payload}
        Path(resources.posterior).write_text(json.dumps(payload), encoding="utf-8")
    assert [cfg["Index"] for cfg in resources.load_configurations()] == [
        "_second",
        "_first",
    ]
    assert resources.load_configurations(1) == (
        {"Index": "_second", "pamset_udm": {"lambda": 1.2}},
    )
    assert len(resources.load_configurations(2)) == 2
    assert json.loads(Path(resources.posterior).read_text(encoding="utf-8")) == payload


def test_configuration_mutation_cannot_affect_next_load(resources):
    configurations = resources.load_configurations(1)
    configurations[0]["pamset_udm"]["lambda"] = 99
    configurations[0]["Index"] = "changed"
    assert resources.load_configurations(1) == (
        {"Index": "_second", "pamset_udm": {"lambda": 1.2}},
    )


@pytest.mark.parametrize("count", [True, 1.5, "1"])
def test_noninteger_counts_rejected(resources, count):
    with pytest.raises(TypeError, match="integer"):
        resources.load_configurations(count)


@pytest.mark.parametrize("count", [0, -1, 3])
def test_invalid_counts_rejected(resources, count):
    with pytest.raises(ValueError):
        resources.load_configurations(count)


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"configurations": []},
        {"configurations": {}},
        [None],
        [{"pamset_udm": {}}],
        [{"Index": ""}],
        [{"Index": True}],
        [{"Index": 1.5}],
        [{"Index": ["bad"]}],
        [{"Index": "same"}, {"Index": "same"}],
        [{"Index": "ok"}, {}],
    ],
)
def test_invalid_posterior_rejected_even_outside_selected_prefix(resources, payload):
    Path(resources.posterior).write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="CICERO"):
        resources.load_configurations(1)


def test_integer_id_is_preserved_without_string_coercion(resources):
    Path(resources.posterior).write_text('[{"Index": 42}]', encoding="utf-8")
    assert resources.load_configurations()[0]["Index"] == 42


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_json_parameters_rejected(resources, token):
    Path(resources.posterior).write_text(
        f'[{{"Index": "a", "pamset_udm": {{"lambda": {token}}}}}]',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Non-finite"):
        resources.load_configurations()


def test_malformed_json_is_explicit_error(resources):
    Path(resources.posterior).write_text("{", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        resources.load_configurations()