"""CICERO-SCM adapter for AR7 emissions scenarios."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING, ClassVar

import pandas as pd

from openscm_runner.output import OpenSCMRunnerOutput
from openscm_runner.output_specs import OutputSpecs, validate_output_request

from .configuration import CiceroAdapterConfiguration
from .output import OUTPUT_UNITS, translate_outputs
from .running import NativeRunner, check_native_version, run_native
from .scenario import CiceroScenarioPolicy, prepare_scenario

if TYPE_CHECKING:
    from openscm_runner.ar_scenarios import AdapterAR7Scenario


class CiceroAR7ScenarioAdapter:
    """
    Run AR7 emissions scenarios with an explicitly configured CICERO-SCM

    Historical emissions, concentrations and natural forcing come from the
    configured resources. A9 land-use forcing is calculated from historical
    and scenario AFOLU. The AR7 history and forcing choices remain unstable.
    An exact model version and expected checksums for every resource are
    required before running; paths alone do not identify a calibration.
    """

    supported_output_variables: ClassVar[frozenset[str]] = frozenset(OUTPUT_UNITS)
    """Output variables this adapter can provide"""

    def __init__(
        self,
        configuration: CiceroAdapterConfiguration[CiceroScenarioPolicy],
        *,
        _runner: NativeRunner = run_native,
    ) -> None:
        if not isinstance(configuration, CiceroAdapterConfiguration):
            msg = "configuration must be a CiceroAdapterConfiguration"
            raise TypeError(msg)
        if not isinstance(configuration.policy, CiceroScenarioPolicy):
            msg = "AR7 configuration requires CiceroScenarioPolicy"
            raise TypeError(msg)
        self.configuration = configuration
        self._runner = _runner

    def __call__(
        self,
        ar7_scenarios: tuple[pd.DataFrame, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """Run one output per input, preserving scenario and member order"""
        configuration = self.configuration
        expected = configuration.expected_resource_sha256
        if expected is None:
            msg = "Expected SHA-256 checksums for all CICERO resources are required"
            raise ValueError(msg)
        if configuration.model_version is None:
            msg = "An expected CICERO model_version is required"
            raise ValueError(msg)
        configuration.resources.verify_sha256(expected)
        check_native_version(configuration.model_version)
        configurations = configuration.resources.load_configurations(
            configuration.testing_only_n_members
        )
        member_ids = tuple(item["Index"] for item in configurations)
        if len({str(member) for member in member_ids}) != len(member_ids):
            msg = "CICERO posterior member IDs are not unique when represented as strings"
            raise ValueError(msg)
        if configuration.run_checks:
            validate_output_request(self, output_specs)
        if not isinstance(ar7_scenarios, tuple):
            msg = "ar7_scenarios must be a tuple of scenario dataframes"
            raise TypeError(msg)
        if not ar7_scenarios:
            return ()
        prepared: list[dict[str, object]] = []
        metadata: list[dict[str, object]] = []
        for position, frame in enumerate(ar7_scenarios):
            if not isinstance(frame, pd.DataFrame):
                msg = "Each AR7 input must be a pandas DataFrame"
                raise TypeError(msg)
            collisions = {"run_id", "climate_model", "ensemble_member"} & set(
                frame.index.names
            )
            if collisions:
                msg = f"Reserved metadata levels: {sorted(collisions)}"
                raise ValueError(msg)
            prepared.append(
                prepare_scenario(
                    frame,
                    configuration.resources,
                    configuration.policy,
                    scenname=f"scenario-{position}",
                )
            )
            scenario_metadata: dict[str, object] = {}
            for name in frame.index.names:
                if not isinstance(name, str) or not name:
                    msg = "Scenario index level names must be non-empty strings"
                    raise TypeError(msg)
                if name not in ("variable", "unit", "region"):
                    scenario_metadata[name] = frame.index.get_level_values(name)[0]
            metadata.append(scenario_metadata)
        result = self._runner(
            configuration.resources,
            deepcopy(configurations),
            prepared,
            output_specs.output_variables,
            min(configuration.n_workers, len(prepared) * len(configurations)),
            configuration.executor,
        )
        return translate_outputs(result, ar7_scenarios, metadata, member_ids, output_specs)


if TYPE_CHECKING:

    def _check_ar7_protocol(adapter: CiceroAR7ScenarioAdapter) -> AdapterAR7Scenario:
        return adapter