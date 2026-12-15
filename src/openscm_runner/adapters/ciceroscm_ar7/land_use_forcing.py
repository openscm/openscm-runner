"""AFOLU-derived land-use and irrigation forcing for AR7 scenarios."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from math import fsum, isfinite
from numbers import Integral, Real

import pandas as pd

LAND_USE_ALBEDO_ERF = -0.11
IRRIGATION_ERF = 0.00


def _annual_emissions(emissions: pd.Series[float]) -> list[float]:
    if not isinstance(emissions, pd.Series):
        msg = "AFOLU emissions must be a pandas Series indexed by year"
        raise TypeError(msg)
    if emissions.empty:
        msg = "AFOLU emissions must not be empty"
        raise ValueError(msg)
    years = list(emissions.index)
    if any(isinstance(year, bool) or not isinstance(year, Integral) for year in years):
        msg = "AFOLU years must be integers, not strings or booleans"
        raise TypeError(msg)
    if any(right != left + 1 for left, right in pairwise(years)):
        msg = "AFOLU years must be unique, increasing and consecutive"
        raise ValueError(msg)
    values: list[float] = []
    for year, value in emissions.items():
        if isinstance(value, bool) or not isinstance(value, Real):
            msg = f"AFOLU emissions at {year} must be real numbers"
            raise TypeError(msg)
        if not isfinite(value):
            msg = f"AFOLU emissions at {year} must be finite"
            raise ValueError(msg)
        values.append(float(value))
    return values


@dataclass(frozen=True)
class AFOLULandUseForcing:
    """
    Derive combined land-use and irrigation forcing relative to 1750

    The historical total excludes the 1750 sample (sum of 1751-2023).
    All emissions must use the same mass basis and scale. The caller is
    responsible for unit conversion and for supplying AFOLU emissions,
    rather than total or fossil CO2 emissions.
    """

    cumulative_emissions_through_2023: float
    land_use_albedo_erf: float = LAND_USE_ALBEDO_ERF
    irrigation_erf: float = IRRIGATION_ERF

    def __post_init__(self) -> None:
        """Validate the historical total and forcing parameters"""
        for name in ("land_use_albedo_erf", "irrigation_erf"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, Real):
                msg = f"{name} must be a real number"
                raise TypeError(msg)
            if not isfinite(value):
                msg = f"{name} must be finite"
                raise ValueError(msg)
        if not isfinite(self.land_use_albedo_erf + self.irrigation_erf):
            msg = "Combined land-use and irrigation ERF must be finite"
            raise ValueError(msg)
        total = self.cumulative_emissions_through_2023
        if isinstance(total, bool) or not isinstance(total, Real):
            msg = "Cumulative AFOLU emissions must be a real number"
            raise TypeError(msg)
        if not isfinite(total) or total == 0:
            msg = "Cumulative AFOLU emissions must be finite and non-zero"
            raise ValueError(msg)

    @classmethod
    def from_history(
        cls,
        emissions: pd.Series[float],
        *,
        land_use_albedo_erf: float = LAND_USE_ALBEDO_ERF,
        irrigation_erf: float = IRRIGATION_ERF,
    ) -> AFOLULandUseForcing:
        """Initialise from complete annual historical emissions for 1750-2023"""
        values = _annual_emissions(emissions)
        if emissions.index[0] != 1750 or emissions.index[-1] != 2023:
            msg = "Historical AFOLU emissions must cover 1750 through 2023"
            raise ValueError(msg)
        return cls(
            fsum(values[1:]),
            land_use_albedo_erf=land_use_albedo_erf,
            irrigation_erf=irrigation_erf,
        )

    def calculate(self, emissions: pd.Series[float]) -> pd.Series[float]:
        """
        Calculate forcing for history starting in 1750 or scenarios in 2023/2024

        A scenario's 2023 sample is not accumulated again; its agreement with
        history must be checked separately. No clipping or state updates are
        performed, so repeated calls can share the same historical reference.
        """
        values = _annual_emissions(emissions)
        historical = emissions.index[0] == 1750
        if emissions.index[0] not in (1750, 2023, 2024):
            msg = "AFOLU emissions must start in 1750, 2023 or 2024"
            raise ValueError(msg)
        total = 0.0 if historical else float(self.cumulative_emissions_through_2023)
        forcing = []
        for year, value in zip(emissions.index, values, strict=True):
            if (historical and year > 1750) or year > 2023:
                total += value
            result = (self.land_use_albedo_erf + self.irrigation_erf) * (
                total / self.cumulative_emissions_through_2023
            )
            if not isfinite(total) or not isfinite(result):
                msg = f"Non-finite cumulative AFOLU or forcing at {year}"
                raise ValueError(msg)
            forcing.append(result)
        return pd.Series(
            forcing,
            index=emissions.index.copy(),
            name="Effective Radiative Forcing|Land-use Albedo",
            dtype=float,
        )