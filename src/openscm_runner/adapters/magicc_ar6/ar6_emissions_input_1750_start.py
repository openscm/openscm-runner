"""
MAGICC AR6 adapter for AR6-style emissions from 1750

How the runs are set up:

1. **MAGICC spins up for 20 years before 1750 ([SPIN_UP_YEARS][(m).]).**
   MAGICC starts in 1730 ([MAGICC_START_YEAR][(m).])
   with everything held at its 1750 state:
   the input's 1750 emissions (except CO2, which is zero,
   because MAGICC's carbon cycle starts in equilibrium with no emissions),
   MAGICC's 1750 concentrations
   (only used for the starting state and the CH4 and N2O budgets, see point 2),
   the aerosol etc. files at their 1750 values
   and no natural forcing
   (in AR6, MAGICC starts in 1750 at zero temperature).
   MAGICC's pre-industrial reference year (`RF_PREIND_REFERENCEYR`)
   is the start year (`RF_INITIALIZATION_METHOD = "JUMPSTART"`, as in AR6),
   so every pre-industrial reference is the 1750 state.
   Output is returned from 1750.
   This follows what the (since removed) CMIP pre-industrial branch adapters did
   (openscm-runner commit 95cc778).
2. **Every gas is emissions-driven, spin-up included.**
   In MAGICC's AR6 setup (and the AR6 scenario adapters),
   every gas group is concentration-driven until 2015
   (with MAGICC's historical concentrations)
   and only switches to emissions after that.
   Here, every gas group (CO2, CH4, N2O, F-gases, Montreal Protocol gases,
   [GAS_GROUPS][(m).]) is emissions-driven from the start,
   so history follows from the input's emissions, not MAGICC's concentrations.
   This is the main difference from the AR6 scenario adapters.
    - CH4 and N2O: MAGICC derives (constant) natural emissions
      from the budget over 10 years
      (MAGICC's concentrations and lifetimes and the input's emissions).
      By default, this is the budget over the last 10 years of the spin-up
      ([PRE_INDUSTRIAL_BUDGET_YEAR][(m).]),
      so the natural emissions balance the 1750 concentrations
      with the input's 1750 emissions
      ([MAGICCAR6AdapterAR6EmissionsInput1750Start.natural_ch4_n2o_balance][(m).]).
      AR6 uses budgets over 1995-2004 (CH4) and 1982-1991 (N2O),
      which you can choose instead, see the warning below.
    - Halogenated gases: MAGICC has no natural emissions for these,
      so the input's emissions are totals (including natural emissions,
      e.g. of CH3Cl and CH3Br, as in AR6 scenarios).
    - When the carbon cycle and CH4/N2O lifetime feedbacks start
      (1900, 1927 and 1925) is left as in AR6.
      MAGICC uses the CH4 lifetime in 1927 for the years before 1927,
      so if the input's emissions change by 1927 (as they do in history),
      CH4 drifts a little in the spin-up
      (with RCMIP's history, from 731.4 ppb to 737.3 ppb in 1750).
      Starting the feedbacks in 1730 instead would remove this,
      but makes historical CH4 far too high
      (with RCMIP's history, over 2000 ppb in 2014).
3. **Emissions** are written to a `.SCEN7` file for the whole run.
   MAGICC wants the non-CO2 emissions split into
   fossil/industrial (`I`) and biomass burning (`B`).
   We split the input's totals using the split of MAGICC's own
   historical emissions in each year up to 2014 (the last year of its history),
   held at the 2014 split after that
   ([split_into_sectors][(m).]).
   After 2014, this is exactly what MAGICC does itself
   with the totals in AR6 scenario runs.
4. **Direct aerosol, aerosol-cloud (via optical thicknesses),
   BC on snow, land-use albedo and mineral dust forcing.**
   MAGICC v7.5.3 takes these from its historical files
   (to 2015, 2000 for land use and mineral dust)
   and only uses emissions to extend the files beyond their last year.
   If we used MAGICC's historical files,
   the input's historical emissions wouldn't affect these forcings
   (and the forcing would jump if the input's history isn't MAGICC's history).
   So we write these files ourselves, for the whole run,
   from the input's emissions ([EmissionsDrivenFile][(m).]).
   In each year up to [PATTERN_YEAR][(m).],
   the relationship between emissions and the files' values
   (including its regional pattern)
   is the one in MAGICC's history in that year.
   After that, it is held at its [PATTERN_YEAR][(m).] value,
   using MAGICC's own extension rules
   ([EMISSIONS_DRIVEN_FILE_RULES][(m).]), as MAGICC does itself
   after its history ends.
   So if the input's history is MAGICC's history,
   these files are MAGICC's history files.
   The natural optical thicknesses (sea salt, natural OC)
   and natural SOx emissions are constant in MAGICC's files,
   so they are left as they are.
5. **Aerosol normalisation (`RF_REGIONS_NORMYEAR`).**
   MAGICC v7.5.3 normalises the aerosol-cloud forcing
   (and the regional split of nitrate forcing and other aerosol patterns)
   by their change in `RF_REGIONS_NORMYEAR` (2000 in AR6)
   (see the CMIP pre-industrial branch adapters, openscm-runner commit 95cc778,
   for the details).
   If that is the input's year 2000,
   the normalisation depends on the input:
   e.g. with emissions held at their 1750 values,
   the change in 2000 is (close to) zero,
   so MAGICC either fails (NaN forcing) or blows tiny changes up
   to the calibrated size of the forcing.
   So we put MAGICC's historical aerosol state in 2000
   (its aerosol and aerosol/ozone precursor emissions
   and the aerosol etc. files) into two anchor years after the output
   (after a year which holds the input's last values,
   and followed by one more, see [get_anchor_years][(m).])
   and make the first of these `RF_REGIONS_NORMYEAR`.
   So the normalisation is always MAGICC's historical one, as in AR6.
   These are buffer years, so their output is never returned.
   (MAGICC's AR6 distribution also has `RF_*_YR = 2019` settings,
   but moving these to an anchor year changed nothing, so we leave them.)
6. **Solar and volcanic forcing** are MAGICC's AR6 (CMIP6) natural forcing
   from 1750 (natural forcing isn't part of the input).
   For testing, you can switch them off
   ([MAGICCAR6AdapterAR6EmissionsInput1750Start.testing_only_zero_natural_forcing][(m).]).

/// warning | History doesn't exactly reproduce AR6
AR6's MAGICC runs are concentration-driven to 2015.
Here, history is emissions-driven.
So, even with MAGICC's own historical emissions as input
(which RCMIP's CMIP6 history is, to within ~1e-6, except C5F12),
historical concentrations (hence temperatures) differ from AR6:
MAGICC's carbon cycle and its natural CH4 and N2O emissions
(see point 2) don't reproduce the historical concentrations exactly.
N2O is the biggest difference.
MAGICC's AR6 N2O lifetime and historical emissions can't reproduce
both a pre-industrial balance and the historical rise:
with natural emissions balancing pre-industrial (the default),
N2O is about 15 ppb too high in 2014,
with AR6's budget years it is about 19 ppb too low in 2014
(and falls by about 20 ppb from 1750 to 1900).
The calibration (the AR6 probabilistic distribution) was constrained
with the AR6 (concentration-driven history) setup, not this one.
See `NOTES.md` in the FACTS fair2-climate prototype for numbers.
///

/// warning | Holding emissions at their 1750 values doesn't give exactly zero forcing
With every emission held at its 1750 value
(and natural forcing switched off for testing),
CH4 and N2O are constant (to within 1 ppb by 2100),
but:

- the optical thicknesses (aerosol-cloud forcing) and BC on snow
  (`"absolute"` files) follow MAGICC's historical regional pattern
  in each year (see point 4), which changes over time,
  so they change even though the emissions don't.
  With RCMIP's 1750 emissions, this gives about +0.3 to +0.4 W/m^2
  aerosol forcing from 2014 (median over 10-20 members),
  almost all from the biomass burning optical thicknesses.
  (Writing the industrial files as their 1750 value
  plus a sensitivity times the change in emissions since 1750,
  which is exactly constant if emissions are,
  made no difference to this.
  For the biomass burning files, this isn't possible:
  biomass burning emissions barely change in MAGICC's history,
  so the sensitivities are ill-conditioned and MAGICC fails.)
- the biomass burning direct aerosol forcing (`"delta"` files)
  follows MAGICC's history, adjusted by the difference in emissions
- land-use albedo and mineral dust (`"absolute-cumulative"`)
  follow cumulative biosphere CO2 emissions,
  which keep growing if 1750 biosphere CO2 emissions aren't zero
- CO2 rises if the 1750 CO2 emissions aren't zero
  (with RCMIP's 1750 emissions, by about 4 ppm by 2100)

With RCMIP's 1750 emissions, temperature drifts by about +0.14 K by 2014
and +0.2 K by 2300 (median over 20 members), almost all from the aerosols.
With AR6's CH4 and N2O budget years, CH4 and N2O jump to roughly
their recent levels within decades (the natural emissions are then
the whole recent budget).
See `NOTES.md` in the FACTS fair2-climate prototype for numbers.
///

/// note | Where MAGICC averages emissions over each year and the next
As for the AR6 scenario adapters
(see [MAGICCAR6AdapterAR6Scenario][openscm_runner.adapters.magicc_ar6.ar_scenarios.]):
the aerosol forcing and optical thickness MAGICC derives from emissions
are start-of-year values calculated from the average of the emissions
in each year and the next.
The files we write follow the same rule.
///
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, Literal, cast

import numpy as np
import pandas as pd

from openscm_runner.ar6_emissions_input_1750_start import (
    START_YEAR,
    AdapterAR6EmissionsInput1750Start,
    AR6EmissionsInput1750Start,
    verify_ar6_emissions_input_1750_start,
)
from openscm_runner.output import OpenSCMRunnerOutput
from openscm_runner.output_specs import OutputSpecs

from .base import (
    MAGICCAR6AdapterConfiguration,
    MAGICCAR6Experiment,
    get_experiment_levels,
    hold_last_value,
    run_experiments,
)
from .io import (
    FILE_HEADER,
    SHAPE_SPECIFICATIONS,
    decode_unit,
    format_forcing_in,
    format_hemispheric_monthly_forcing_in,
    format_scen7,
    format_tabular_file,
    read_namelist,
    read_tabular_file,
)
from .naming import (
    EMISSIONS_UNIT_CONVERSION_CONTEXTS,
    FGAS_NAMES,
    MHALO_NAMES,
    OUTPUT_VARIABLES,
    SCEN7_EMISSIONS,
    convert_units,
    get_output_variables,
    to_magicc_emissions,
)
from .running import NO_EXTRA_SCENARIO_FILES, MAGICCInstallation

SUPPORTED_OUTPUT_VARIABLES: tuple[str, ...] = tuple(OUTPUT_VARIABLES)
"""Outputs this adapter can provide"""

PATTERN_YEAR = 2013
"""
Last year of MAGICC's history used for the emissions-driven history files

Up to this year, the relationship between emissions and each file's values
follows MAGICC's history, after it, it is held
(see [EmissionsDrivenFile][(m).]).
MAGICC's own extension (used in AR6 scenario runs) starts from
its historical files' last year (2015).
We use the closest year we can:
the files are start-of-year values derived from the average
of each year's emissions and the next year's,
and MAGICC's historical emissions end in 2014,
so 2013 is the last year for which we can derive the relationship.
Files which end earlier (land use and mineral dust, which end in 2000)
use the year before their last year.
"""

INSTALLATION_PRE_INDUSTRIAL_YEAR = 1750
"""Pre-industrial year of MAGICC's historical files"""

EMISSIONS_DRIVEN_FILE_RULES: dict[str, tuple[tuple[str, ...], str]] = {
    "file_soxi_rf": (("SOXI",), "relative"),
    "file_bci_rf": (("BCI",), "relative"),
    "file_oci_rf": (("OCI",), "relative"),
    "file_soxb_rf": (("SOXB",), "delta"),
    "file_bcb_rf": (("BCB",), "delta"),
    "file_ocb_rf": (("OCB",), "delta"),
    "file_bcsnow_rf": (("BCI", "BCB"), "absolute"),
    "file_soxi_ot": (("SOXI",), "absolute"),
    "file_soxnb_ot": (("SOXB", "SOXN"), "absolute"),
    "file_bci_ot": (("BCI",), "absolute"),
    "file_bcb_ot": (("BCB",), "absolute"),
    "file_oci_ot": (("OCI",), "absolute"),
    "file_ocb_ot": (("OCB",), "absolute"),
    "file_landuse_rf": (("CO2B",), "absolute-cumulative"),
    "file_mineraldust_rf": (("CO2B",), "absolute-cumulative"),
}
"""
History files which respond to emissions: the emissions which drive each one
and the rule MAGICC v7.5.3 uses to extend it beyond its last year

The rules (from `EXTRAP_RF_WITH_EMIS` and
`extend_rf_box_from_switchyear_with_emissions` in MAGICC v7.5.3,
with the settings in the AR6 probabilistic distribution
and MAGICC's defaults):

- `"relative"`: proportional to emissions relative to pre-industrial (1750)
  (`RF_*_DIR_APPLY = 2`)
- `"delta"`: the change in emissions is added
  (with the sign of the forcing),
  times the emissions' share in each hemisphere (0.5)
  (`RF_*_DIR_APPLY = 3`, MAGICC's default for the biomass burning species,
  which the AR6 distribution doesn't change)
- `"absolute"`: proportional to emissions
  (optical thicknesses and BC on snow)
- `"absolute-cumulative"`: proportional to cumulative emissions
  (land-use albedo and mineral dust, driven by cumulative biosphere CO2 emissions,
  cumulative since 1750)

`SOXN` is MAGICC's natural SOx emissions (constant).
"""

HEMISPHERE_EMISSIONS_SHARE = 0.5
"""Share of global emissions MAGICC puts in each hemisphere (for global input)"""

AEROSOL_GASES: tuple[str, ...] = ("SOX", "CO", "NMVOC", "NOX", "BC", "OC", "NH3")
"""Aerosol and aerosol/ozone precursor species (MAGICC's names, as totals)"""

SECTOR_SPLIT_GASES: tuple[str, ...] = ("CH4", "N2O", *AEROSOL_GASES)
"""
Gases whose totals we split into fossil/industrial and biomass burning

MAGICC's names, see [split_into_sectors][(m).].
"""

SCEN7_GASES: tuple[str, ...] = (
    "CO2I",
    "CO2B",
    *(f"{gas}{sector}" for gas in SECTOR_SPLIT_GASES for sector in ("I", "B")),
    *FGAS_NAMES,
    *MHALO_NAMES,
)
"""Gases we write into the `.SCEN7` file (MAGICC's names)"""

GAS_GROUPS: tuple[str, ...] = ("co2", "ch4", "n2o", "fgas", "mhalo")
"""MAGICC's gas groups (each switches from concentrations to emissions together)"""

INCOMPLETE_FILE_UNITS: dict[tuple[str, str], str] = {
    ("C5F12", "kt"): "kt C5F12 / yr",
}
"""
Units of historical emissions files which give an incomplete unit

Keys are MAGICC's name for the gas and the unit the file gives,
values are the unit to use instead.
MAGICC v7.5.3's C5F12 file gives `kt`:
like the other halogenated gases' files, it is kt of the gas per year.
"""

SPIN_UP_YEARS = 20
"""
Number of years MAGICC runs before 1750, with everything held at its 1750 value

See the module docstring.
"""

MAGICC_START_YEAR = START_YEAR - SPIN_UP_YEARS
"""Year MAGICC starts (the spin-up's first year)"""

PRE_INDUSTRIAL_BUDGET_YEAR = START_YEAR - 1
"""
Last year of the CH4 and N2O budgets if natural emissions balance pre-industrial

MAGICC derives natural CH4 and N2O emissions from the budget over the
10 years to this year (`CH4_LASTBUDGETYEAR`, `N2O_LASTBUDGETYEAR`),
i.e. over spin-up years (1740-1749), when everything is at its 1750 value.
"""

AR6_BUDGET_YEARS: dict[str, int] = {
    "ch4_lastbudgetyear": 2004,
    "n2o_lastbudgetyear": 1991,
}
"""AR6's (MAGICC's default) last CH4 and N2O budget years"""

SPIN_UP_ZERO_EMISSIONS: tuple[str, ...] = ("CO2I", "CO2B")
"""
Emissions which are zero over the spin-up (rather than their 1750 values)

MAGICC's carbon cycle starts in equilibrium with no CO2 emissions,
so the input's 1750 CO2 emissions start in 1750.
"""

NATURAL_FORCING_SETTINGS: tuple[str, ...] = ("file_solar_rf", "file_volcanic_rf")
"""Settings which point MAGICC at its natural forcing files"""

SPIN_UP_HELD_FILE_SETTINGS: tuple[str, ...] = (
    "file_co2_conc",
    "file_ch4_conc",
    "file_n2o_conc",
    "fgas_files_conc",
    "mhalo_files_conc",
    "file_solar_rf",
    "file_volcanic_rf",
)
"""
MAGICC's default files we rewrite with their 1750 values held over the spin-up

The concentrations are only used before the switch to emissions
(i.e. for the starting state and the natural CH4 and N2O budgets).
MAGICC's default volcanic forcing is NaN before 1750
and its solar forcing isn't at its 1750 value.
"""

NORMALISATION_YEAR = 2000
"""
AR6's (MAGICC's default) `RF_REGIONS_NORMYEAR`

MAGICC normalises aerosol-cloud forcing (and the regional patterns of other
aerosol forcings) by their values in this year.
We put MAGICC's historical state in this year into anchor years
after the output (see the module docstring).
"""

LAST_HISTORY_YEAR = 2014
"""Last year of MAGICC's historical emissions"""

ANCHOR_N_YEARS = 2
"""
Number of anchor years which hold MAGICC's [NORMALISATION_YEAR][(m).] state

Two (the state in [NORMALISATION_YEAR][(m).] and the year after),
so the state holds at both the start and the end of the year
(MAGICC uses start-of-year values,
some calculated from the average of each year's and the next year's emissions,
and annual emissions).
The first of these is `RF_REGIONS_NORMYEAR`.
"""

SCENARIO_FILE = "OPENSCM_RUNNER_EMMS.SCEN7"
ZERO_SOLAR_FILE = "OPENSCM_RUNNER_ZERO_SOLAR_RF.IN"
ZERO_VOLCANIC_FILE = "OPENSCM_RUNNER_ZERO_VOLCANIC_RF.MON"


def _read_defaults(installation: MAGICCInstallation) -> dict[str, Any]:
    return read_namelist(installation.run_dir / "MAGCFG_DEFAULTALL.CFG")["nml_allcfgs"]


def load_historical_emissions(installation: MAGICCInstallation) -> pd.DataFrame:
    """
    Load the installation's historical emissions

    Each file's unit is read from the file
    (see [INCOMPLETE_FILE_UNITS][(m).] for the exceptions)
    and the emissions are converted to MAGICC's units.

    Parameters
    ----------
    installation
        MAGICC installation

    Returns
    -------
    :
        Global emissions of each gas in [SCEN7_GASES][(m).]
        plus natural SOx emissions (`"SOXN"`),
        in MAGICC's units (`variable` and `unit` index levels),
        years as columns.
        Back-filled with the first value if a file starts later than another
        (MAGICC does the same).
    """
    defaults = _read_defaults(installation)
    files = {
        **dict(zip(FGAS_NAMES, defaults["fgas_files_emis"], strict=True)),
        **dict(zip(MHALO_NAMES, defaults["mhalo_files_emis"], strict=True)),
    }
    values = {}
    units = {}
    for gas in (*SCEN7_GASES, "SOXN"):
        filename = files[gas] if gas in files else defaults[f"file_{gas.lower()}_emis"]
        data, specifications = read_tabular_file(installation.run_dir / filename)
        values[gas] = data.sum(axis="index")
        file_unit = specifications["THISFILE_UNITS"]
        units[gas] = INCOMPLETE_FILE_UNITS.get((gas, file_unit), decode_unit(file_unit))

    raw = pd.DataFrame(values).T.sort_index(axis="columns").bfill(axis="columns")
    gases = list(raw.index)
    raw.index = pd.MultiIndex.from_tuples(
        [(gas, units[gas]) for gas in gases], names=["variable", "unit"]
    )
    # Natural SOx emissions are in the same units as SOx emissions
    specs = [SCEN7_EMISSIONS["SOX" if gas == "SOXN" else gas] for gas in gases]
    out = convert_units(
        raw,
        [spec.unit for spec in specs],
        callable_name="load_historical_emissions",
        contexts=EMISSIONS_UNIT_CONVERSION_CONTEXTS,
    )
    out.index = pd.MultiIndex.from_tuples(
        [(gas, spec.magicc_unit) for gas, spec in zip(gases, specs, strict=True)],
        names=["variable", "unit"],
    )

    return out


def get_industrial_shares(historical_emissions: pd.DataFrame) -> pd.DataFrame:
    """
    Get the fossil/industrial share of each gas in MAGICC's historical emissions

    Parameters
    ----------
    historical_emissions
        Output of [load_historical_emissions][(m).]

    Returns
    -------
    :
        Share of the total which is fossil/industrial (`I`)
        for each gas in [SECTOR_SPLIT_GASES][(m).], years as columns.
        Where the total is zero, the share is that of the closest year
        with non-zero emissions (or zero if there isn't one).
    """
    hist = historical_emissions.droplevel("unit")
    shares = {}
    for gas in SECTOR_SPLIT_GASES:
        industrial = cast("pd.Series[float]", hist.loc[f"{gas}I"])
        total = industrial + cast("pd.Series[float]", hist.loc[f"{gas}B"])
        share = (industrial / total.where(total != 0.0)).ffill().bfill().fillna(0.0)
        shares[gas] = share

    return pd.DataFrame(shares).T


def split_into_sectors(
    totals: pd.DataFrame, industrial_shares: pd.DataFrame
) -> pd.DataFrame:
    """
    Split emissions totals into fossil/industrial and biomass burning

    Each year uses the split of MAGICC's historical emissions in that year.
    After the last year of MAGICC's history, the split in its last year is held
    (this is what MAGICC does itself with totals in a `.SCEN7` file).

    Parameters
    ----------
    totals
        Emissions in MAGICC's names and units
        (`variable` and `unit` index levels), years as columns.
        CO2 as `CO2I` and `CO2B`, other gases as totals.

    industrial_shares
        Output of [get_industrial_shares][(m).]

    Returns
    -------
    :
        Emissions of each gas in [SCEN7_GASES][(m).]
        (`variable` and `unit` index levels, MAGICC's units)
    """
    years = totals.columns
    shares = industrial_shares.reindex(columns=years).ffill(axis="columns")
    if shares.isna().to_numpy().any():  # pragma: no cover
        msg = "The input starts before MAGICC's historical emissions"
        raise ValueError(msg)

    units = dict(
        zip(
            totals.index.get_level_values("variable"),
            totals.index.get_level_values("unit"),
            strict=True,
        )
    )
    values = totals.droplevel("unit")

    rows = {}
    out_units = {}
    for gas in SCEN7_GASES:
        if gas in values.index:
            rows[gas] = values.loc[gas]
            out_units[gas] = units[gas]
            continue

        total_gas, sector = gas[:-1], gas[-1]
        share = shares.loc[total_gas]
        rows[gas] = values.loc[total_gas] * (share if sector == "I" else 1.0 - share)
        out_units[gas] = units[total_gas]

    out = pd.DataFrame(rows).T
    out.index = pd.MultiIndex.from_tuples(
        [(gas, out_units[gas]) for gas in out.index], names=["variable", "unit"]
    )

    return out


@dataclass(frozen=True)
class EmissionsDrivenFile:
    """
    A history file which we write from emissions

    Each value in the file is a linear function of the emissions that drive it.
    In each year up to [pattern_year][(c).],
    the relationship (each box's sensitivity to the drivers)
    is the one in MAGICC's history in that year.
    After [pattern_year][(c).], the relationship is held at its
    [pattern_year][(c).] value (as MAGICC does itself after its history ends).
    If the drivers are MAGICC's historical emissions,
    the file is MAGICC's history file (up to [pattern_year][(c).]).

    For each box (northern ocean, northern land, southern ocean, southern land)
    and year, by rule (see [EMISSIONS_DRIVEN_FILE_RULES][(m).]):

    - `"relative"`: `sensitivity * (drivers - drivers_in_1750)`,
      with `sensitivity = history_value / (history_drivers - history_drivers_in_1750)`
    - `"absolute"` and `"absolute-cumulative"`: `sensitivity * drivers`,
      with `sensitivity = history_value / history_drivers`
    - `"delta"`: `history_value + sign * 0.5 * (drivers - history_drivers)`,
      where `sign` is the sign of the history value in [pattern_year][(c).]

    `drivers` is the sum of the emissions of [drivers][(c).]
    (accumulated since 1750 for `"absolute-cumulative"`),
    averaged over each year and the next
    (the rule MAGICC uses for these files,
    see the note in the module docstring).
    """

    setting: str
    """The setting that points MAGICC at the file (e.g. `"file_soxi_rf"`)"""

    drivers: tuple[str, ...]
    """
    Emissions which drive the file (MAGICC's names)

    These are summed.
    """

    rule: str
    """How the file responds to emissions (see [EMISSIONS_DRIVEN_FILE_RULES][(m).])"""

    pattern_year: int
    """Last year of MAGICC's history which is used"""

    history_values: pd.DataFrame
    """
    MAGICC's history file: one row per box, years (1750 to [pattern_year][(c).])
    as columns
    """

    history_drivers: pd.Series[float]
    """
    MAGICC's historical drivers (averaged over each year and the next,
    accumulated if the rule is `"absolute-cumulative"`),
    years (1750 to [pattern_year][(c).]) as the index
    """

    def get_drivers(self, emissions: pd.DataFrame) -> pd.Series[float]:
        """
        Get the drivers of the file from emissions

        Parameters
        ----------
        emissions
            Global emissions, indexed by MAGICC's name for each gas,
            including (at least) [drivers][(c).], years from 1750 as columns

        Returns
        -------
        :
            Drivers, averaged over each year and the next
            (the last year is held), years as the index
        """
        drivers = emissions.loc[list(self.drivers)].sum(axis="index")
        if self.rule == "absolute-cumulative":
            drivers = drivers.cumsum()

        midyear = (drivers + drivers.shift(-1)) / 2
        midyear.iloc[-1] = midyear.iloc[-2]

        return midyear

    def values(self, emissions: pd.DataFrame) -> pd.DataFrame:
        """
        Get the file's values

        Parameters
        ----------
        emissions
            Global emissions, indexed by MAGICC's name for each gas,
            including (at least) [drivers][(c).], years from 1750 as columns

        Returns
        -------
        :
            The file's values: one row per box, years as columns
        """
        drivers = self.get_drivers(emissions)
        years = drivers.index
        # After the pattern year, hold the relationship
        history_values = self.history_values.reindex(columns=years).ffill(axis=1)
        history_drivers = self.history_drivers.reindex(years).ffill()

        if self.rule == "delta":
            sign = np.where(self.history_values[self.pattern_year] < 0.0, -1.0, 1.0)
            delta = HEMISPHERE_EMISSIONS_SHARE * (drivers - history_drivers)

            return history_values + np.outer(sign, delta.to_numpy())

        if self.rule == "relative":
            offset = history_drivers - self.history_drivers.iloc[0]
            # Close to 1750, the history is too close to pre-industrial
            # to give a useful sensitivity, so use the first useful one.
            # (Neither the history nor the drivers are far from pre-industrial
            # in these years, so this has little effect.)
            threshold = RELATIVE_SENSITIVITY_THRESHOLD * abs(offset.iloc[-1])
            offset = offset.where(offset.abs() >= threshold)
            sensitivities = (history_values / offset).bfill(axis=1)
            scale = drivers - drivers.iloc[0]
        elif self.rule in ("absolute", "absolute-cumulative"):
            sensitivities = (
                history_values / history_drivers.where(history_drivers != 0.0)
            ).bfill(axis=1)
            scale = drivers
        else:  # pragma: no cover
            raise NotImplementedError(self.rule)

        return sensitivities * scale


RELATIVE_SENSITIVITY_THRESHOLD = 0.01
"""
Threshold below which we don't use a year's `"relative"` sensitivity

As a fraction of the change in the drivers from 1750 to the pattern year
(see [EmissionsDrivenFile][(m).]).
"""


def derive_emissions_driven_files(
    installation: MAGICCInstallation, pattern_year: int = PATTERN_YEAR
) -> tuple[EmissionsDrivenFile, ...]:
    """
    Derive the emissions-driven history files from the installation's history

    See [EmissionsDrivenFile][(m).] for how they are used.

    Parameters
    ----------
    installation
        MAGICC installation

    pattern_year
        Last year of MAGICC's history to use
        (the year before each file's last year, if that is earlier)

    Returns
    -------
    :
        The emissions-driven history files
    """
    defaults = _read_defaults(installation)
    # Only the values are used (they're in MAGICC's units)
    historical_emissions = load_historical_emissions(installation).droplevel("unit")

    out = []
    for setting, (drivers, rule) in EMISSIONS_DRIVEN_FILE_RULES.items():
        data, _ = read_tabular_file(installation.run_dir / defaults[setting])
        data.columns = data.columns.astype(int)
        year = min(pattern_year, int(data.columns.max()) - 1)
        years = range(INSTALLATION_PRE_INDUSTRIAL_YEAR, year + 1)
        # Some files start after 1750 (e.g. land use, 1765, with a value of zero)
        history_values = data.reindex(columns=years).bfill(axis=1).astype(float)

        edf = EmissionsDrivenFile(
            setting=setting,
            drivers=drivers,
            rule=rule,
            pattern_year=year,
            history_values=history_values,
            history_drivers=pd.Series(dtype=float),
        )
        history_drivers = edf.get_drivers(
            historical_emissions.loc[:, INSTALLATION_PRE_INDUSTRIAL_YEAR:]
        ).loc[list(years)]
        out.append(dataclasses.replace(edf, history_drivers=history_drivers))

    return tuple(out)


def make_history_files(  # noqa: PLR0913
    installation: MAGICCInstallation,
    emissions_driven_files: Sequence[EmissionsDrivenFile],
    *,
    emissions: pd.DataFrame,
    normalisation_state: NormalisationState,
    anchor_years: list[int],
    end_year: int,
) -> tuple[dict[str, str], dict[str, str]]:
    """
    Make the aerosol, land use etc. history files from emissions

    Parameters
    ----------
    installation
        MAGICC installation (the source of the files' layout)

    emissions_driven_files
        The files to calculate from emissions

    emissions
        Global emissions, indexed by MAGICC's name for each gas,
        including all the drivers of `emissions_driven_files`,
        years from 1750 (to at least the input's last year) as columns

    normalisation_state
        MAGICC's historical state in [NORMALISATION_YEAR][(m).]

    anchor_years
        Years which hold the normalisation state (see the module docstring)

    end_year
        Last year of the run

    Returns
    -------
    files :
        File name to contents

    settings :
        Settings which point MAGICC at the files
    """
    defaults = _read_defaults(installation)

    files = {}
    settings = {}
    for edf in emissions_driven_files:
        data, specifications = read_tabular_file(
            installation.run_dir / defaults[edf.setting]
        )
        name = f"OPENSCM_RUNNER_{edf.setting.upper().removeprefix('FILE_')}.IN"
        files[name] = format_tabular_file(
            prepend_spin_up(
                anchor(
                    edf.values(emissions),
                    normalisation_state.file_values[edf.setting],
                    anchor_years=anchor_years,
                    end_year=end_year,
                )
            ),
            # The file's shape changes, so we don't copy the specifications
            # that describe it (`format_tabular_file` writes them)
            specifications={
                k: v for k, v in specifications.items() if k not in SHAPE_SPECIFICATIONS
            },
            header=(
                f"{FILE_HEADER} (layout of {defaults[edf.setting]}, "
                f"calculated from {'+'.join(edf.drivers)} emissions)"
            ),
            label_rows={"YEARS": [str(v) for v in data.index]},
        )
        settings[edf.setting] = name

    return files, settings


@dataclass(frozen=True)
class NormalisationState:
    """
    MAGICC's historical aerosol state in [NORMALISATION_YEAR][(m).] and the next year

    See the module docstring.
    """

    emissions: pd.DataFrame
    """Emissions (MAGICC's names as the index), the two years as columns"""

    file_values: dict[str, pd.DataFrame]
    """Values of each emissions-driven file (by setting) in the two years"""


def get_normalisation_state(
    installation: MAGICCInstallation,
    emissions_driven_files: Sequence[EmissionsDrivenFile],
) -> NormalisationState:
    """
    Get MAGICC's historical aerosol state in [NORMALISATION_YEAR][(m).]

    Parameters
    ----------
    installation
        MAGICC installation

    emissions_driven_files
        The emissions-driven history files

    Returns
    -------
    :
        MAGICC's historical state in [NORMALISATION_YEAR][(m).] and the next year
    """
    historical = load_historical_emissions(installation).droplevel("unit")
    historical = historical.loc[:, INSTALLATION_PRE_INDUSTRIAL_YEAR:LAST_HISTORY_YEAR]
    years = list(range(NORMALISATION_YEAR, NORMALISATION_YEAR + ANCHOR_N_YEARS))

    return NormalisationState(
        emissions=historical.loc[:, years],
        file_values={
            # With MAGICC's historical emissions, these are MAGICC's history files
            edf.setting: edf.values(historical).loc[:, years]
            for edf in emissions_driven_files
        },
    )


def get_anchor_years(last_year: int) -> tuple[list[int], int]:
    """
    Get the years after the output which hold MAGICC's normalisation state

    Parameters
    ----------
    last_year
        Last year of the input

    Returns
    -------
    anchor_years :
        Years which hold the [NORMALISATION_YEAR][(m).] state
        (the first is `RF_REGIONS_NORMYEAR`)

    end_year :
        Last year of the run
    """
    # A year holding the input's last values (so the output's last year
    # sees no change in the next year), then the anchors,
    # then one more year (MAGICC's last-year bug, see `END_YEAR_BUFFER`)
    anchor_years = list(range(last_year + 2, last_year + 2 + ANCHOR_N_YEARS))

    return anchor_years, anchor_years[-1] + 1


def anchor(
    values: pd.DataFrame,
    normalisation_values: pd.DataFrame,
    *,
    anchor_years: list[int],
    end_year: int,
    rows: Sequence[str] | None = None,
) -> pd.DataFrame:
    """
    Extend values to the end of the run, with the normalisation state in the anchors

    Parameters
    ----------
    values
        Values, years (to at least the input's last year) as columns

    normalisation_values
        Values in [NORMALISATION_YEAR][(m).] and the next year
        (see [NormalisationState][(m).]), same index as `values`

    anchor_years
        Years which hold the normalisation state

    end_year
        Last year of the run

    rows
        Rows to anchor (others are held at their last value), all if `None`

    Returns
    -------
    :
        Values to `end_year`
    """
    out = (
        values.loc[:, : anchor_years[0] - 1]
        .reindex(columns=range(int(values.columns[0]), end_year + 1))
        .ffill(axis="columns")
    )
    rows = list(out.index) if rows is None else list(rows)
    for anchor_year, year in zip(
        anchor_years, normalisation_values.columns, strict=True
    ):
        out.loc[rows, anchor_year] = normalisation_values.loc[rows, year].to_numpy()

    # The final year holds the last anchor
    out.loc[rows, end_year] = out.loc[rows, anchor_years[-1]]

    return out


def prepend_spin_up(
    values: pd.DataFrame, *, zero_rows: Sequence[str] = ()
) -> pd.DataFrame:
    """
    Prepend the spin-up years (1730-1749), holding the 1750 values

    Parameters
    ----------
    values
        Values, integer years from 1750 as columns

    zero_rows
        Rows (first index level) which are zero over the spin-up instead

    Returns
    -------
    :
        Values, integer years from [MAGICC_START_YEAR][(m).] as columns
    """
    if int(values.columns[0]) != START_YEAR:  # pragma: no cover
        msg = f"Expected values from {START_YEAR}, received {values.columns[0]}"
        raise ValueError(msg)

    spin_up = pd.DataFrame(
        np.repeat(values[[START_YEAR]].to_numpy(), SPIN_UP_YEARS, axis=1),
        index=values.index,
        columns=range(MAGICC_START_YEAR, START_YEAR),
    )
    if zero_rows:
        is_zero = spin_up.index.get_level_values(0).isin(list(zero_rows))
        spin_up.loc[is_zero, :] = 0.0

    return pd.concat([spin_up, values], axis="columns")


def make_spin_up_held_files(
    installation: MAGICCInstallation,
    *,
    settings: Sequence[str],
    zero_settings: Sequence[str] = (),
) -> tuple[dict[str, str], dict[str, Any]]:
    """
    Rewrite MAGICC's default files with their 1750 values held over the spin-up

    For monthly files, the mean over 1750 is held.

    Parameters
    ----------
    installation
        MAGICC installation (the source of the files)

    settings
        Settings which point MAGICC at the files to rewrite
        (each setting is a file name or a list of file names)

    zero_settings
        Settings in `settings` whose files are zero over the spin-up instead

    Returns
    -------
    files :
        File name to contents

    settings :
        Settings which point MAGICC at the files
    """
    defaults = _read_defaults(installation)
    files = {}
    out_settings: dict[str, Any] = {}
    for setting in settings:
        filenames = defaults[setting]
        is_list = isinstance(filenames, list)
        new_names = []
        for filename in filenames if is_list else [filenames]:
            if not filename:
                # Gases without a file (e.g. Halon1202's concentrations)
                new_names.append(filename)
                continue

            data, specifications = read_tabular_file(installation.run_dir / filename)
            annualsteps = int(specifications.get("THISFILE_ANNUALSTEPS", 1))
            times = np.array([float(t) for t in data.columns])
            after = data.loc[:, times >= START_YEAR]
            held = data.loc[:, (times >= START_YEAR) & (times < START_YEAR + 1)].mean(
                axis="columns"
            )
            if setting in zero_settings:
                held = held * 0.0
            spin_up_times = [
                round(year + step / annualsteps, 3) if annualsteps > 1 else year
                for year in range(MAGICC_START_YEAR, START_YEAR)
                for step in range(annualsteps)
            ]
            spin_up = pd.DataFrame(
                np.repeat(held.to_numpy()[:, np.newaxis], len(spin_up_times), axis=1),
                index=data.index,
                columns=spin_up_times,
            )
            name = f"OPENSCM_RUNNER_SPINUP_{filename}"
            files[name] = format_tabular_file(
                pd.concat([spin_up, after], axis="columns"),
                specifications={
                    k: v
                    for k, v in specifications.items()
                    if k not in SHAPE_SPECIFICATIONS
                },
                header=(
                    f"{FILE_HEADER} ({filename}, "
                    + (
                        "zero"
                        if setting in zero_settings
                        else f"its {START_YEAR} value"
                    )
                    + f" before {START_YEAR})"
                ),
                label_rows={"YEARS": [str(v) for v in data.index]},
                annualsteps=annualsteps,
            )
            new_names.append(name)

        out_settings[setting] = new_names if is_list else new_names[0]

    return files, out_settings


def make_zero_natural_forcing_files(
    *, first_year: int, last_year: int
) -> tuple[dict[str, str], dict[str, Any]]:
    """
    Make solar and volcanic forcing files which are zero for the whole run

    Only for testing (see
    [MAGICCAR6AdapterAR6EmissionsInput1750Start.testing_only_zero_natural_forcing][(m).]).

    Parameters
    ----------
    first_year
        First year to write

    last_year
        Last year to write

    Returns
    -------
    files :
        File name to contents

    settings :
        Settings which point MAGICC at the files
    """
    zeros = pd.Series(0.0, index=range(first_year, last_year + 1))
    files = {
        ZERO_SOLAR_FILE: format_forcing_in("SOLAR_RF", zeros),
        ZERO_VOLCANIC_FILE: format_hemispheric_monthly_forcing_in(
            "VOLCANIC_ANNUAL_RF", zeros
        ),
    }
    settings = {
        "file_solar_rf": ZERO_SOLAR_FILE,
        "file_volcanic_rf": ZERO_VOLCANIC_FILE,
    }

    return files, settings


def make_ar6_emissions_input_1750_start_experiments(
    inputs: tuple[AR6EmissionsInput1750Start, ...],
    *,
    output_variables: Mapping[str, str],
    installation: MAGICCInstallation,
    natural_ch4_n2o_balance: Literal["pre-industrial", "ar6"] = "pre-industrial",
    zero_natural_forcing: bool = False,
) -> list[MAGICCAR6Experiment]:
    """
    Make the experiments to run AR6-style emissions from 1750

    See the module docstring for how they are set up.
    The inputs aren't verified here (that's up to the adapter).

    Parameters
    ----------
    inputs
        Inputs to run (each one is exactly one experiment)

    output_variables
        Output variables to return: our name to MAGICC's name

    installation
        MAGICC installation (the source of the history files)

    natural_ch4_n2o_balance
        What MAGICC's natural CH4 and N2O emissions balance
        (see [MAGICCAR6AdapterAR6EmissionsInput1750Start.natural_ch4_n2o_balance][(m).])

    zero_natural_forcing
        Whether to set solar and volcanic forcing to zero (for testing only)

    Returns
    -------
    :
        One experiment per input, in the same order as `inputs`
    """
    historical_emissions = load_historical_emissions(installation)
    industrial_shares = get_industrial_shares(historical_emissions)
    soxn = float(historical_emissions.droplevel("unit").loc["SOXN"].iloc[-1])
    emissions_driven_files = derive_emissions_driven_files(installation)
    normalisation_state = get_normalisation_state(installation, emissions_driven_files)

    held_settings = (
        [s for s in SPIN_UP_HELD_FILE_SETTINGS if s not in NATURAL_FORCING_SETTINGS]
        if zero_natural_forcing
        else list(SPIN_UP_HELD_FILE_SETTINGS)
    )
    held_files, held_file_settings = make_spin_up_held_files(
        installation,
        settings=held_settings,
        # In AR6, MAGICC starts in 1750 at zero temperature,
        # so no natural forcing before 1750
        zero_settings=NATURAL_FORCING_SETTINGS,
    )
    if natural_ch4_n2o_balance == "pre-industrial":
        budget_settings = {
            "ch4_lastbudgetyear": PRE_INDUSTRIAL_BUDGET_YEAR,
            "n2o_lastbudgetyear": PRE_INDUSTRIAL_BUDGET_YEAR,
        }
    elif natural_ch4_n2o_balance == "ar6":
        budget_settings = AR6_BUDGET_YEARS
    else:  # pragma: no cover
        raise NotImplementedError(natural_ch4_n2o_balance)

    experiments = []
    for inp in inputs:
        last_year = int(inp.columns.max())
        anchor_years, end_year = get_anchor_years(last_year)
        # One extra (held) year, so the drivers' average over each year and the next
        # is the last year's value in the last year
        emissions = split_into_sectors(
            hold_last_value(to_magicc_emissions(inp), 1), industrial_shares
        )
        driver_emissions = pd.concat(
            [
                emissions.droplevel("unit"),
                pd.DataFrame({"SOXN": soxn}, index=emissions.columns).T,
            ]
        )
        history_files, history_settings = make_history_files(
            installation,
            emissions_driven_files,
            emissions=driver_emissions,
            normalisation_state=normalisation_state,
            anchor_years=anchor_years,
            end_year=end_year,
        )
        scenario_emissions = anchor(
            emissions.droplevel("unit"),
            normalisation_state.emissions.loc[
                list(emissions.index.get_level_values("variable"))
            ],
            anchor_years=anchor_years,
            end_year=end_year,
            rows=[f"{gas}{sector}" for gas in AEROSOL_GASES for sector in ("I", "B")],
        ).set_axis(emissions.index, axis="index")
        natural_files, natural_settings = (
            make_zero_natural_forcing_files(
                first_year=MAGICC_START_YEAR, last_year=end_year
            )
            if zero_natural_forcing
            else ({}, {})
        )
        experiments.append(
            MAGICCAR6Experiment(
                files={
                    **held_files,
                    **history_files,
                    **natural_files,
                    SCENARIO_FILE: format_scen7(
                        prepend_spin_up(
                            scenario_emissions, zero_rows=SPIN_UP_ZERO_EMISSIONS
                        )
                    ),
                },
                settings={
                    "file_emisscen": SCENARIO_FILE,
                    **NO_EXTRA_SCENARIO_FILES,
                    **held_file_settings,
                    **history_settings,
                    **natural_settings,
                    # Emissions-driven for the whole run (spin-up included)
                    **{
                        f"{group}_switchfromconc2emis_year": MAGICC_START_YEAR
                        for group in GAS_GROUPS
                    },
                    **budget_settings,
                    # Everything is relative to the (held) spin-up state
                    "rf_initialization_method": "JUMPSTART",
                    "rf_preind_referenceyr": MAGICC_START_YEAR,
                    "rf_total_runmodus": "ALL",
                    # Normalise aerosols with MAGICC's historical state
                    # (see the module docstring)
                    "rf_regions_normyear": anchor_years[0],
                },
                start_year=MAGICC_START_YEAR,
                end_year=end_year,
                output_first_year=START_YEAR,
                output_last_year=last_year,
                output_variables=output_variables,
                experiment_levels=get_experiment_levels(inp),
            )
        )

    return experiments


@dataclass(frozen=True, kw_only=True)
class MAGICCAR6AdapterAR6EmissionsInput1750Start:
    """
    MAGICC AR6 adapter for AR6-style emissions from 1750

    For experiment details, see
    [AdapterAR6EmissionsInput1750Start][openscm_runner.ar6_emissions_input_1750_start.running.].
    For how MAGICC is set up, see the module docstring.
    """

    supported_output_variables: ClassVar[frozenset[str]] = frozenset(
        SUPPORTED_OUTPUT_VARIABLES
    )
    """Output variables this adapter can provide"""

    configuration: MAGICCAR6AdapterConfiguration
    """Configuration to run with"""

    natural_ch4_n2o_balance: Literal["pre-industrial", "ar6"] = "pre-industrial"
    """
    What MAGICC's natural CH4 and N2O emissions balance

    MAGICC derives (constant) natural CH4 and N2O emissions
    from the budget over 10 years
    (MAGICC's concentrations, lifetimes and the input's emissions).

    - `"pre-industrial"`: the budget over the spin-up (1740-1749),
      when the concentrations and emissions are held at their 1750 values.
      So with emissions held at their 1750 values, CH4 and N2O don't drift.
      Historical concentrations follow from the input's emissions,
      with MAGICC's AR6 parameters (which weren't calibrated for this,
      see the warning in the module docstring).
    - `"ar6"`: AR6's budget years (1995-2004 for CH4, 1982-1991 for N2O).
      The natural emissions balance MAGICC's historical concentrations
      with the input's emissions in those years.
      So they depend on the input's emissions in those years
      and, e.g., with emissions held at their 1750 values,
      the natural emissions are far too high
      (they make up the whole of the recent budget).
    """

    testing_only_zero_natural_forcing: bool = False
    """
    Set solar and volcanic forcing to zero (for testing only)

    E.g. to check what happens when emissions are held at their 1750 values.

    /// warning | Use with caution
    If you set this, the runs aren't the AR6 setup:
    don't use them for anything other than testing.
    ///
    """

    def __call__(
        self,
        ar6_emissions: tuple[AR6EmissionsInput1750Start, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """Run the experiments"""
        if self.configuration.run_checks:
            verify_ar6_emissions_input_1750_start(ar6_emissions)

        experiments = make_ar6_emissions_input_1750_start_experiments(
            ar6_emissions,
            output_variables=get_output_variables(
                output_specs.output_variables, SUPPORTED_OUTPUT_VARIABLES
            ),
            installation=self.configuration.installation,
            natural_ch4_n2o_balance=self.natural_ch4_n2o_balance,
            zero_natural_forcing=self.testing_only_zero_natural_forcing,
        )

        return run_experiments(experiments, configuration=self.configuration)


if TYPE_CHECKING:
    # mypy checks that the adapter satisfies its protocol.
    # Nothing in here runs, so nothing is initialised.
    def _check(
        adapter: MAGICCAR6AdapterAR6EmissionsInput1750Start,
    ) -> AdapterAR6EmissionsInput1750Start:
        return adapter
