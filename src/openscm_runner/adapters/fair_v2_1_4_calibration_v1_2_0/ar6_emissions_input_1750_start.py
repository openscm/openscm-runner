"""
FaIR v2.1.4 with calibration v1.2.0, driven by AR6-style emissions from 1750

The setup is FACTS' (`fair2_project_climate` in FACTS' fair2-climate module):
the same species configuration, calibration, solar and volcanic forcing
and configuration of FaIR.
Those files don't ship with this package, so you pass their locations in
([FaIRFiles][(m).]).

/// warning | Prototype
This hasn't been through openscm-runner's acceptance testing.
It reproduces `fair2_project_climate` to float32 precision
when its testing-only switches are set
(`testing_only_nox_aviation`, `testing_only_start_of_year_output`),
see the FACTS fair2-climate prototype's `NOTES.md`.
///
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from openscm_runner.ar6_emissions_input_1750_start import (
    START_YEAR,
    AR6EmissionsInput1750Start,
    verify_ar6_emissions_input_1750_start,
)
from openscm_runner.optional_dependencies import import_optional_dependency
from openscm_runner.output import EnsembleMemberResult, OpenSCMRunnerOutput
from openscm_runner.output_specs import OutputSpecs, validate_output_request

FAIR_VERSION = "2.1.4"
"""
The FaIR version this adapter is for

FaIR's response depends on both the model version and the calibration,
so both are part of the adapter's identity.
The adapter raises if a different version of FaIR is installed.
The calibration (https://zenodo.org/records/8399112, v1.2.0, 1001 members)
was made with FaIR v2.1.1; FACTS runs it with FaIR v2.1.4.
"""

EXTRA = "fair-v2-1-4-calibration-v1-2-0"
"""The optional extra of openscm-runner which installs what this adapter needs"""

GMST_OVER_GSAT = 1.0 / 1.04
"""
Ratio of GMST to GSAT change used to get GMST from FaIR

FaIR's surface temperature is treated as GSAT.
FaIR doesn't calculate GMST, so we use a constant ratio,
the default of openscm-runner v1's FaIR adapter.
This is a choice to revisit (FACTS needs to decide whether it wants GMST or GSAT).
"""

OCEAN_SHARE_OF_HEAT_CONTENT = 0.92
"""
Share of the change in total Earth system heat content which is in the ocean

FaIR's `ocean_heat_content_change` is the integral of the
top-of-atmosphere imbalance over the whole Earth, i.e. the change in
total Earth system heat content (ocean, land, atmosphere, ice),
despite its name.
To get the change in ocean heat content, we use a constant share,
the default of openscm-runner v1's FaIR adapter
(AR6 WG1 Chapter 7 gives 91% for 1971-2018,
MAGICC's AR6 setup gives about 91%).
"""

SUPPORTED_OUTPUT_VARIABLES: tuple[str, ...] = (
    "Surface Air Temperature Change",
    "Surface Air Ocean Blended Temperature Change",
    "Heat Content",
    "Heat Content|Ocean",
    "Effective Radiative Forcing",
)
"""Outputs this adapter can provide"""

SCENARIO = "openscm-runner"
"""Name of the (single) scenario in each FaIR run"""

HALOGENATED_SPECIES: tuple[str, ...] = (
    "CFC-11",
    "CFC-12",
    "CFC-113",
    "CFC-114",
    "CFC-115",
    "HCFC-22",
    "HCFC-141b",
    "HCFC-142b",
    "CCl4",
    "CHCl3",
    "CH2Cl2",
    "CH3Cl",
    "CH3CCl3",
    "CH3Br",
    "Halon-1202",
    "Halon-1211",
    "Halon-1301",
    "Halon-2402",
    "CF4",
    "C2F6",
    "C3F8",
    "c-C4F8",
    "C4F10",
    "C5F12",
    "C6F14",
    "C7F16",
    "C8F18",
    "NF3",
    "SF6",
    "SO2F2",
    "HFC-125",
    "HFC-134a",
    "HFC-143a",
    "HFC-152a",
    "HFC-227ea",
    "HFC-23",
    "HFC-236fa",
    "HFC-245fa",
    "HFC-32",
    "HFC-365mfc",
    "HFC-4310mee",
)
"""FaIR's halogenated species"""

FAIR_TO_AR6_EMISSIONS: dict[str, str] = {
    "CO2 FFI": "Emissions|CO2|Fossil",
    "CO2 AFOLU": "Emissions|CO2|Biosphere",
    "CH4": "Emissions|CH4",
    "N2O": "Emissions|N2O",
    "Sulfur": "Emissions|SOx",
    "BC": "Emissions|BC",
    "OC": "Emissions|OC",
    "NH3": "Emissions|NH3",
    "NOx": "Emissions|NOx",
    "VOC": "Emissions|NMVOC",
    "CO": "Emissions|CO",
    **{s: f"Emissions|{s.replace('-', '')}" for s in HALOGENATED_SPECIES},
}
"""
FaIR's name for each emissions species to openscm-runner's (AR6) name

FaIR's `NOx aviation` (which drives contrail forcing)
isn't in the AR6-style input (see
[FaIRAdapterAR6EmissionsInput1750Start.testing_only_nox_aviation][(m).]).
"""


@dataclass(frozen=True, kw_only=True)
class FaIRFiles:
    """The files that define FACTS' FaIR setup"""

    calibration_file: Path
    """Calibrated, constrained parameters (`calibrated_constrained_parameters.csv`)"""

    species_config_file: Path
    """Species configuration (`species_configs_properties_calibration1.2.0.csv`)"""

    volcanic_erf_file: Path
    """Volcanic ERF on FaIR's timebounds, 1750-2101"""

    solar_erf_file: Path
    """Solar ERF on FaIR's timebounds"""


@dataclass(frozen=True, kw_only=True)
class FaIRAdapterAR6EmissionsInput1750Start:
    """
    FaIR v2.1.4, calibration v1.2.0, for AR6-style emissions from 1750

    Satisfies openscm-runner's `AdapterAR6EmissionsInput1750Start` protocol.

    The setup is the same as `fair2_project_climate`'s
    (see `_configure` for the details, which are copied from there),
    except:

    - only the AR6-style emissions are input.
      FaIR's `NOx aviation` emissions (which drive its contrail forcing)
      aren't part of the input, so they are zero
      (unless `testing_only_nox_aviation` is given).
      So there is no contrail forcing
      (about -0.1 K GSAT in 2100 for ssp245, compared with
      `fair2_project_climate`). AR6-style scenarios don't give any aviation
      information, so getting FaIR's contrails back would need a custom solution.
    - the output for each year is the mean over the year
      (the mean of FaIR's values at the start of the year and the next),
      `fair2_project_climate` uses the value at the start of the year
      (unless `testing_only_start_of_year_output` is set).
    """

    supported_output_variables: ClassVar[frozenset[str]] = frozenset(
        SUPPORTED_OUTPUT_VARIABLES
    )
    """Output variables this adapter can provide"""

    files: FaIRFiles
    """The files that define the setup"""

    run_checks: bool = True
    """Whether to verify the inputs before running"""

    testing_only_n_members: int | None = None
    """
    Only run the first this many members of the ensemble (for testing only)

    /// warning | Use with caution
    If you set this, the outputs are not the calibrated distribution:
    don't use them for anything other than testing.
    ///
    """

    testing_only_nox_aviation: pd.Series[float] | None = None
    """
    Aviation NOx emissions (Mt NO2 / yr, years as the index) (for testing only)

    The AR6-style input doesn't have aviation NOx, which FaIR needs
    for its contrail forcing.
    This lets you provide it, e.g. to compare with `fair2_project_climate`
    (which takes it from RCMIP).
    It's the same for every input.
    """

    testing_only_zero_natural_forcing: bool = False
    """
    Switch solar and volcanic forcing off (for testing only)

    E.g. for a control run (emissions held at their 1750 values).
    """

    testing_only_start_of_year_output: bool = False
    """
    Return the values at the start of each year rather than annual means
    (for testing only)

    This is what `fair2_project_climate` returns,
    so this is useful for comparing with it.
    """

    def __call__(
        self,
        ar6_emissions: tuple[AR6EmissionsInput1750Start, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """
        Run the experiments

        Parameters
        ----------
        ar6_emissions
            Inputs to run (each element is exactly one experiment)

        output_specs
            Outputs to return

        Returns
        -------
        :
            One output per input, in the same order as `ar6_emissions`
        """
        if self.run_checks:
            verify_ar6_emissions_input_1750_start(ar6_emissions)
            validate_output_request(self, output_specs)

        return tuple(self._run_one(inp, output_specs) for inp in ar6_emissions)

    def _run_one(
        self, inp: pd.DataFrame, output_specs: OutputSpecs
    ) -> OpenSCMRunnerOutput:
        fair = _import_fair("FaIRAdapterAR6EmissionsInput1750Start")
        initialise = _import_fair_module("fair.interface").initialise
        read_properties = _import_fair_module("fair.io").read_properties

        last_year = int(inp.columns.max())

        f = fair.FAIR(ch4_method="Thornhill2021")
        f.define_time(START_YEAR, last_year + 1, 1)
        f.define_scenarios([SCENARIO])

        df_configs = pd.read_csv(self.files.calibration_file, index_col=0)
        if self.testing_only_n_members is not None:
            df_configs = df_configs.iloc[: self.testing_only_n_members]

        f.define_configs(df_configs.index)
        species, properties = read_properties(filename=self.files.species_config_file)
        f.define_species(species, properties)
        f.allocate()

        self._fill_emissions(f, inp)
        self._configure(f, df_configs)

        initialise(f.concentration, f.species_configs["baseline_concentration"])
        initialise(f.forcing, 0)
        initialise(f.temperature, 0)
        initialise(f.cumulative_emissions, 0)
        initialise(f.airborne_emissions, 0)

        f.run(progress=False)

        return self._to_output(f, inp, output_specs, last_year=last_year)

    def _fill_emissions(self, f: Any, inp: pd.DataFrame) -> None:
        openscm_units = import_optional_dependency(
            "openscm_units",
            requirement="openscm-units",
            callable_name="FaIRAdapterAR6EmissionsInput1750Start",
            extra=EXTRA,
        )
        fill = _import_fair_module("fair.interface").fill
        desired_emissions_units = _import_fair_module(
            "fair.structure.units"
        ).desired_emissions_units

        ur = openscm_units.unit_registry
        emissions = inp.droplevel(
            [n for n in inp.index.names if n not in ("variable", "unit")]
        )
        n_timepoints = len(f.timepoints)
        for specie in f.species:
            if f.properties_df.loc[specie, "input_mode"] != "emissions":
                continue

            fair_unit = desired_emissions_units[specie]
            values: np.ndarray[Any, Any]
            if specie == "NOx aviation":
                if self.testing_only_nox_aviation is None:
                    values = np.zeros(n_timepoints)
                else:
                    values = self.testing_only_nox_aviation.reindex(
                        inp.columns
                    ).to_numpy(dtype=float)

            else:
                selected = emissions.xs(FAIR_TO_AR6_EMISSIONS[specie], level="variable")
                (unit,) = selected.index
                with ur.context("NOx_conversions"):
                    factor = ur.Quantity(1.0, unit).to(fair_unit).magnitude

                values = selected.iloc[0].to_numpy(dtype=float) * factor

            # Emissions in year y are on FaIR's timepoint y + 0.5
            fill(f.emissions, values[:, None], specie=specie, scenario=SCENARIO)

    def _configure(self, f: Any, df_configs: pd.DataFrame) -> None:
        # Copied from `fair2_project_climate`
        # (with the solar and volcanic forcing not hard-coded to 1750-2300)
        fill = _import_fair_module("fair.interface").fill

        timebounds = np.round(f.timebounds).astype(int)
        df_solar = pd.read_csv(self.files.solar_erf_file, index_col="year")
        df_volcanic = pd.read_csv(self.files.volcanic_erf_file, index_col="timebounds")
        solar_forcing = df_solar["erf"].reindex(timebounds).ffill().to_numpy()
        # Zero after the end of the file (2101)
        volcanic_forcing = df_volcanic["erf"].reindex(timebounds).fillna(0.0).to_numpy()
        if self.testing_only_zero_natural_forcing:
            solar_forcing = np.zeros_like(solar_forcing)
            volcanic_forcing = np.zeros_like(volcanic_forcing)

        trend_shape = np.ones(timebounds.size)
        n_trend = min(271, timebounds.size)
        trend_shape[:n_trend] = np.linspace(0, 1, 271)[:n_trend]

        fill(
            f.forcing,
            volcanic_forcing[:, None, None]
            * df_configs["fscale_Volcanic"].to_numpy().squeeze(),
            specie="Volcanic",
        )
        solar_trend = (
            trend_shape[:, None, None]
            * df_configs["fscale_solar_trend"].to_numpy().squeeze()
        )
        if self.testing_only_zero_natural_forcing:
            solar_trend = np.zeros_like(solar_trend)

        fill(
            f.forcing,
            solar_forcing[:, None, None]
            * df_configs["fscale_solar_amplitude"].to_numpy().squeeze()
            + solar_trend,
            specie="Solar",
        )

        fill(
            f.climate_configs["ocean_heat_capacity"],
            df_configs.loc[:, "clim_c1":"clim_c3"].to_numpy(),
        )
        fill(
            f.climate_configs["ocean_heat_transfer"],
            df_configs.loc[:, "clim_kappa1":"clim_kappa3"].to_numpy(),
        )
        fill(
            f.climate_configs["deep_ocean_efficacy"],
            df_configs["clim_epsilon"].to_numpy().squeeze(),
        )
        fill(
            f.climate_configs["gamma_autocorrelation"],
            df_configs["clim_gamma"].to_numpy().squeeze(),
        )
        fill(
            f.climate_configs["sigma_eta"],
            df_configs["clim_sigma_eta"].to_numpy().squeeze(),
        )
        fill(
            f.climate_configs["sigma_xi"],
            df_configs["clim_sigma_xi"].to_numpy().squeeze(),
        )
        fill(f.climate_configs["seed"], df_configs["seed"])
        fill(f.climate_configs["stochastic_run"], True)
        fill(f.climate_configs["use_seed"], True)
        fill(f.climate_configs["forcing_4co2"], df_configs["clim_F_4xCO2"])

        f.fill_species_configs(filename=self.files.species_config_file)

        # carbon cycle
        for setting, column in (
            ("iirf_0", "cc_r0"),
            ("iirf_airborne", "cc_rA"),
            ("iirf_uptake", "cc_rU"),
            ("iirf_temperature", "cc_rT"),
        ):
            fill(
                f.species_configs[setting],
                df_configs[column].to_numpy().squeeze(),
                specie="CO2",
            )

        # aerosol indirect
        fill(
            f.species_configs["aci_scale"], df_configs["aci_beta"].to_numpy().squeeze()
        )
        for specie, column in (
            ("Sulfur", "aci_shape_so2"),
            ("BC", "aci_shape_bc"),
            ("OC", "aci_shape_oc"),
        ):
            fill(
                f.species_configs["aci_shape"],
                df_configs[column].to_numpy().squeeze(),
                specie=specie,
            )

        # aerosol direct
        for specie in (
            "BC",
            "CH4",
            "N2O",
            "NH3",
            "NOx",
            "OC",
            "Sulfur",
            "VOC",
            "Equivalent effective stratospheric chlorine",
        ):
            fill(
                f.species_configs["erfari_radiative_efficiency"],
                df_configs[f"ari_{specie}"],
                specie=specie,
            )

        # forcing scaling
        for specie in (
            "CO2",
            "CH4",
            "N2O",
            "Stratospheric water vapour",
            "Contrails",
            "Light absorbing particles on snow and ice",
            "Land use",
        ):
            fill(
                f.species_configs["forcing_scale"],
                df_configs[f"fscale_{specie}"].to_numpy().squeeze(),
                specie=specie,
            )

        # the halogenated gases all take the same scale factor
        for specie in HALOGENATED_SPECIES:
            if specie == "Halon-1202":
                # `fair2_project_climate` doesn't scale Halon-1202
                continue

            fill(
                f.species_configs["forcing_scale"],
                df_configs["fscale_minorGHG"].to_numpy().squeeze(),
                specie=specie,
            )

        # ozone
        for specie in (
            "CH4",
            "N2O",
            "Equivalent effective stratospheric chlorine",
            "CO",
            "VOC",
            "NOx",
        ):
            fill(
                f.species_configs["ozone_radiative_efficiency"],
                df_configs[f"o3_{specie}"],
                specie=specie,
            )

        # initial value of CO2 concentration (but not baseline for forcing)
        fill(
            f.species_configs["baseline_concentration"],
            df_configs["cc_co2_concentration_1750"].to_numpy().squeeze(),
            specie="CO2",
        )

    def _to_output(
        self,
        f: Any,
        inp: pd.DataFrame,
        output_specs: OutputSpecs,
        *,
        last_year: int,
    ) -> OpenSCMRunnerOutput:
        # On FaIR's timebounds (start of each year, last_year + 1 included):
        # (timebounds, config)
        surface_temperature = f.temperature.loc[
            dict(scenario=SCENARIO, layer=0)
        ].to_numpy()
        heat_content = f.ocean_heat_content_change.loc[
            dict(scenario=SCENARIO)
        ].to_numpy()
        erf = f.forcing_sum.loc[dict(scenario=SCENARIO)].to_numpy()

        raw: dict[str, tuple[np.ndarray[Any, Any], str]] = {
            "Surface Air Temperature Change": (surface_temperature, "K"),
            "Surface Air Ocean Blended Temperature Change": (
                surface_temperature * GMST_OVER_GSAT,
                "K",
            ),
            "Heat Content": (heat_content, "J"),
            "Heat Content|Ocean": (heat_content * OCEAN_SHARE_OF_HEAT_CONTENT, "J"),
            "Effective Radiative Forcing": (erf, "W/m^2"),
        }

        years = list(range(START_YEAR, last_year + 1))
        n_years = len(years)

        def to_annual(values: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
            if self.testing_only_start_of_year_output:
                return values[:n_years]

            annual: np.ndarray[Any, Any] = (
                values[:n_years] + values[1 : n_years + 1]
            ) / 2.0

            return annual

        experiment_levels = {
            str(name): inp.index.get_level_values(str(name))[0]
            for name in inp.index.names
            if name not in ("variable", "region", "unit")
        }
        index = pd.MultiIndex.from_tuples(
            [
                (*experiment_levels.values(), variable, "World", raw[variable][1])
                for variable in output_specs.output_variables
            ],
            names=[*experiment_levels.keys(), "variable", "region", "unit"],
        )
        annual = {v: to_annual(raw[v][0]) for v in output_specs.output_variables}

        members = []
        for i, config in enumerate(f.configs):
            data = pd.DataFrame(
                [annual[v][:, i] for v in output_specs.output_variables],
                index=index,
                columns=years,
            )
            members.append(EnsembleMemberResult.from_success(str(config), data))

        return OpenSCMRunnerOutput(members=tuple(members))


def _import_fair(callable_name: str) -> Any:
    fair = import_optional_dependency(
        "fair",
        requirement=f"fair=={FAIR_VERSION}",
        callable_name=callable_name,
        extra=EXTRA,
    )
    if fair.__version__ != FAIR_VERSION:
        msg = (
            f"`{callable_name}` is for FaIR v{FAIR_VERSION}, "
            f"but FaIR v{fair.__version__} is installed"
        )
        raise ImportError(msg)

    return fair


def _import_fair_module(module: str) -> Any:
    return import_optional_dependency(
        module,
        requirement=f"fair=={FAIR_VERSION}",
        callable_name="FaIRAdapterAR6EmissionsInput1750Start",
        extra=EXTRA,
    )
