"""Construction configuration shared by CICERO-SCM adapters."""

from collections.abc import Mapping
from concurrent.futures import Executor
from dataclasses import dataclass, field
from string import hexdigits
from types import MappingProxyType
from typing import Generic, TypeVar

from .resources import CiceroResources

PolicyT = TypeVar("PolicyT")


@dataclass(frozen=True, slots=True)
class CiceroAdapterConfiguration(Generic[PolicyT]):
    """
    Resources, scientific policy and operational CICERO settings

    A subset of the posterior is for testing only. Its outputs are not a
    representative calibrated distribution. An absent checksum manifest does
    not establish resource identity or approval for a scientific run.
    """

    resources: CiceroResources
    """Explicit local resource paths"""

    policy: PolicyT
    """Scientific interpretation of the resources and experiment"""

    expected_resource_sha256: Mapping[str, str] | None = None
    """Expected resource hashes, independent of the current file contents"""

    n_workers: int = 1
    """Maximum native workers or target task partitions with an executor"""

    run_checks: bool = True
    """Whether to perform optional direct-call checks"""

    testing_only_n_members: int | None = None
    """Number of leading posterior members for testing only"""

    model_version: str | None = None
    """Expected CICERO-SCM version; required when running an adapter"""

    executor: Executor | None = field(default=None, compare=False, repr=False)
    """Caller-owned executor for wrapper tasks; actual concurrency is executor-controlled"""

    def __post_init__(self) -> None:
        """Validate settings and freeze the expected checksum mapping"""
        if not isinstance(self.resources, CiceroResources):
            msg = "resources must be a CiceroResources instance"
            raise TypeError(msg)
        if self.model_version is not None and (
            not isinstance(self.model_version, str) or not self.model_version
        ):
            msg = "model_version must be a non-empty string or None"
            raise TypeError(msg)
        if isinstance(self.n_workers, bool) or not isinstance(self.n_workers, int):
            msg = "n_workers must be a positive integer"
            raise TypeError(msg)
        if self.n_workers <= 0:
            msg = "n_workers must be positive"
            raise ValueError(msg)
        if not isinstance(self.run_checks, bool):
            msg = "run_checks must be a boolean"
            raise TypeError(msg)
        if self.testing_only_n_members is not None:
            if isinstance(self.testing_only_n_members, bool) or not isinstance(
                self.testing_only_n_members, int
            ):
                msg = "testing_only_n_members must be an integer or None"
                raise TypeError(msg)
            if self.testing_only_n_members <= 0:
                msg = "testing_only_n_members must be positive"
                raise ValueError(msg)
        if self.expected_resource_sha256 is not None:
            checksums = dict(self.expected_resource_sha256)
            if any(
                not isinstance(name, str)
                or not name
                or not isinstance(value, str)
                or len(value) != 64
                or any(character not in hexdigits for character in value)
                for name, value in checksums.items()
            ):
                msg = (
                    "expected_resource_sha256 must map non-empty names to "
                    "64-character hexadecimal SHA-256 values"
                )
                raise ValueError(msg)
            object.__setattr__(
                self, "expected_resource_sha256", MappingProxyType(checksums)
            )