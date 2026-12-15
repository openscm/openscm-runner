"""Explicit local resources and member selection for CICERO-SCM."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, fields
from numbers import Integral
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CiceroResources:
    """
    Local inputs required for an emissions-driven scenario

    No files are discovered, downloaded or substituted from model defaults.
    Construction checks file availability, not scientific compatibility,
    schemas, units or temporal coverage.
    """

    posterior: str | Path
    """Calibrated ensemble configurations"""

    gaspam: str | Path
    """Native gas properties"""

    historical_emissions: str | Path
    """Historical emissions in OpenSCM wide CSV format"""

    historical_concentrations: str | Path
    """Historical concentrations in RCMIP wide CSV format"""

    natural_ch4: str | Path
    """Natural methane emissions in CICERO's native format"""

    natural_n2o: str | Path
    """Natural nitrous oxide emissions in CICERO's native format"""

    natural_forcing: str | Path
    """RCMIP solar and volcanic forcing"""

    def __post_init__(self) -> None:
        """Resolve each resource and require a file"""
        for field in fields(self):
            path = Path(getattr(self, field.name)).resolve(strict=True)
            if not path.is_file():
                msg = f"CICERO resource {field.name!r} must be a file: {path}"
                raise IsADirectoryError(msg)
            object.__setattr__(self, field.name, path)

    def manifest(self) -> dict[str, dict[str, str]]:
        """
        Return absolute paths and SHA-256 hashes of the current file bytes

        This is a provenance snapshot, not an approved configuration or a lock.
        """
        result = {}
        for field in fields(self):
            path = Path(getattr(self, field.name))
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                while block := stream.read(1024 * 1024):
                    digest.update(block)
            result[field.name] = {"path": str(path), "sha256": digest.hexdigest()}
        return result

    def verify_sha256(self, expected: Mapping[str, str]) -> None:
        """
        Check current resource bytes against a complete expected manifest

        Parameters
        ----------
        expected
            Expected SHA-256 digest for every resource
        """
        names = {field.name for field in fields(self)}
        supplied = set(expected)
        if supplied != names:
            missing = sorted(names - supplied)
            unknown = sorted(supplied - names)
            msg = (
                "Expected CICERO resource checksums must cover every resource; "
                f"missing {missing!r}, unknown {unknown!r}"
            )
            raise ValueError(msg)
        actual = self.manifest()
        mismatches = [
            name for name in sorted(names) if expected[name] != actual[name]["sha256"]
        ]
        if mismatches:
            msg = (
                "CICERO resource checksum mismatch for "
                f"{mismatches!r}; resource identity is not the expected configuration"
            )
            raise ValueError(msg)

    def load_configurations(
        self, n_members: int | None = None
    ) -> tuple[dict[str, object], ...]:
        """
        Read a deterministic posterior prefix, preserving native member IDs

        Both native JSON layouts (a list, or a configurations envelope) are
        accepted. Validate identities across the entire distribution before
        selection. Each call returns fresh configuration dictionaries.

        Parameters
        ----------
        n_members
            Number of leading members, or all members if None

        Returns
        -------
        :
            Selected native configurations in posterior order
        """
        if n_members is not None:
            if isinstance(n_members, bool) or not isinstance(n_members, Integral):
                msg = "n_members must be an integer or None"
                raise TypeError(msg)
            if n_members <= 0:
                msg = "n_members must be positive"
                raise ValueError(msg)

        with Path(self.posterior).open(encoding="utf-8") as stream:
            payload: object = json.load(stream, parse_constant=_reject_nonfinite)
        if isinstance(payload, dict):
            payload = payload.get("configurations")
        if not isinstance(payload, list) or not payload:
            msg = "CICERO posterior must contain a non-empty configurations list"
            raise ValueError(msg)

        configurations: list[dict[str, object]] = []
        seen: set[str | int] = set()
        for position, configuration in enumerate(payload):
            if not isinstance(configuration, dict):
                msg = f"CICERO configuration {position} must be an object"
                raise ValueError(msg)
            member_id = configuration.get("Index")
            if (
                isinstance(member_id, bool)
                or not isinstance(member_id, (str, int))
                or member_id == ""
            ):
                msg = (
                    f"CICERO configuration {position} needs a non-empty string "
                    "or integer Index"
                )
                raise ValueError(msg)
            if member_id in seen:
                msg = f"Duplicate CICERO posterior Index {member_id!r}"
                raise ValueError(msg)
            seen.add(member_id)
            configurations.append(configuration)

        if n_members is not None and n_members > len(configurations):
            msg = (
                f"Requested {n_members} members but posterior contains "
                f"{len(configurations)}"
            )
            raise ValueError(msg)
        return tuple(configurations[:n_members])


def _reject_nonfinite(value: str) -> object:
    msg = f"Non-finite value {value!r} in CICERO posterior"
    raise ValueError(msg)