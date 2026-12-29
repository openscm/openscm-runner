"""
MCE ARx adapters for assessment report scenarios
"""

from collections.abc import Sequence
from typing import ClassVar
from dataclasses import dataclass, asdict

from pathlib import Path
import re

import numpy as np
import pandas as pd

from mce.model import MCEModel
from mce.core.climate import ClimateModel
from mce.core.carbon import CarbonCycleModel
from mce.core.forcing_ar6 import ForcingModelAR6
from mce.core.gascycle import GasCycleModel
from mce.scenario.definition import ScenarioDefinition
from mce.rcmip3.scenario import ScenarioInputStore
from mce.adapter.data import EnsembleData, ReferenceData

from ...ar_scenarios import AR6Scenario
from ...output import EnsembleMemberResult, OpenSCMRunnerOutput
from ...output_specs import OutputSpecs

from .base import (
    MCEConfig,
    MCEBaseData,
    MCEInputs,
    MCEExperiment,
    MCEReporting,
)


mce_reporting = MCEReporting.default()

AR6_SUPPORTED_OUTPUT_VARIABLES = tuple(mce_reporting.reporting_variables)

# AR6_SUPPORTED_OUTPUT_VARIABLES: tuple[str, ...] = tuple([
#     name for name in OUTPUT_VARIABLES
#     if name in MCE_REPORTING_VARIABLES
# ])
# """Outputs the AR6 scenario adapter can provide"""


TEST_DATA_DIR = (
    Path(__file__).parents[4]
    / 'tests'
    / 'test-data'
)

SCENARIO_DEFINITION_REFERENCE_AR6 = ScenarioDefinition(
    name='esm-allGHG-ssp245_p1',
    input_scenario='esm-allGHG-ssp245_p1',
    reference_scenario='ssp245',
    idealized=False,
    include_nonco2=True,
    c_driven=False,
    year_range=(2015, 2500),
    year_pi_erf=1750,
    year_base=1850,
    year_ecum_base=1850,
    use_gas_cycle=True,
    branch_scenario='esm-allGHG-hist-cmip6_p1',
    branch_year=2015,
    c4mip='',
)


SCENARIOS = {
    # (model, scenario): stem of the output files
    ('AIM/CGE 2.2', 'EN_NPi2020_900f'): 'ar6-aim-cge-2-2-en-npi2020-900f',
    ('GCAM 5.3', 'NGFS2_Current Policies'): 'ar6-gcam-5-3-ngfs2-current-policies',
}


VAR_NAME_MAP = {
    'CO2|Biosphere': 'CO2|AFOLU',
    'CO2|Fossil': 'CO2|FFI',
    'HFC125': 'HFC-125',
    'HFC134a': 'HFC-134a',
    'HFC143a': 'HFC-143a',
    'HFC227ea': 'HFC-227ea',
    'HFC23': 'HFC-23',
    'HFC245fa': 'HFC-245fa',
    'HFC32': 'HFC-32',
    'HFC4310mee': 'HFC-43-10mee',
    'CFC11': 'CFC-11',
    'CFC113': 'CFC-113',
    'CFC114': 'CFC-114',
    'CFC115': 'CFC-115',
    'CFC12': 'CFC-12',
    'HCFC141b': 'HCFC-141b',
    'HCFC142b': 'HCFC-142b',
    'HCFC22': 'HCFC-22',
    'Halon1202': 'Halon-1202',
    'Halon1211': 'Halon-1211',
    'Halon1301': 'Halon-1301',
    'Halon2402': 'Halon-2402',
    'HFC152a': 'HFC-152a',
    'HFC236fa': 'HFC-236fa',
    'HFC365mfc': 'HFC-365mfc',
    'C4F10': 'n-C4F10',
    'C5F12': 'n-C5F12',
    'C6F14': 'n-C6F14',
    'cC4F8': 'c-C4F8',
    'SOx': 'SO2', # variable only
    'VOC': 'NMVOC', # unit only
}

VAR_NAME_IN_UNITS_MAP = {
    var: unit
    for var, unit in VAR_NAME_MAP.items()
    if not var.startswith('CO2') and var not in ['SOx']
}

VAR_NAME_SLCF = ['BC', 'CO', 'NH3', 'NOx', 'OC', 'SO2', 'NMVOC']

UNIT_CONVERSIONS = [
    ('Mt CO2/yr', 'Gt C/yr', 12e-3/44),
    ('kt N2O/yr', 'Mt N2O/yr', 1e-3),
]

@dataclass
class AR6ScenarioInputs:
    infilled_emissions: pd.DataFrame
    temperature_percentiles: pd.DataFrame | None
    var_ids: dict[str, str]
    scenario_id: str

    @classmethod
    def from_file(
        cls,
        iam_model: str,
        iam_scenario: str,
    ) -> 'AR6ScenarioInputs':
        scenario_id = SCENARIOS[(iam_model, iam_scenario)]
        stem = scenario_id
        path_dir = TEST_DATA_DIR / 'ar6-scenarios'

        df = pd.read_csv(path_dir / f'{stem}.csv')

        df['variable'] = df['variable'].str.replace('Emissions|', '')

        id_names = ['model', 'scenario', 'region']
        var_ids={
            name: '/'.join([str(x) for x in df[name].unique()])
            for name in id_names
        }

        return cls(
            infilled_emissions=df,
            temperature_percentiles=(
                pd.read_csv(path_dir / f'{stem}-ar6-gsat-percentiles.csv')
                .dropna(how='all', axis=1)
            ),
            var_ids=var_ids,
            scenario_id=scenario_id,
        )

    @classmethod
    def from_iamc_timeseries(
        cls,
        df: pd.DataFrame,
    ) -> 'AR6ScenarioInputs':
        df = df.reset_index()

        df['variable'] = df['variable'].str.replace('Emissions|', '')

        id_names = ['model', 'scenario', 'region']
        var_ids={
            name: '/'.join([str(x) for x in df[name].unique()])
            for name in id_names
        }

        iam_model = var_ids['model']
        iam_scenario = var_ids['scenario']
        scenario_id = SCENARIOS[(iam_model, iam_scenario)]

        return cls(
            infilled_emissions=df,
            temperature_percentiles=None,
            var_ids=var_ids,
            scenario_id=scenario_id,
        )

    def get_emis(self) -> dict[str, pd.DataFrame]:
        var_name_map = VAR_NAME_MAP
        unit_conversions = UNIT_CONVERSIONS
        var_name_in_units_map = VAR_NAME_IN_UNITS_MAP
        var_name_slcf = VAR_NAME_SLCF

        id_names = ['model', 'scenario', 'region']
        id_names_vu = ['variable', 'unit']

        df = (
            self.infilled_emissions
            .drop(id_names, axis=1)
            .set_index(id_names_vu)
            .rename(int, axis=1)
        )

        df = df.rename(var_name_map, level='variable')

        for unit_in, unit_out, factor in unit_conversions:
            mask = df.index.get_level_values('unit') == unit_in

            if np.any(mask):
                if factor != 1:
                    df.loc[mask] *= factor

                df = df.rename({unit_in: unit_out}, level='unit')

        def rename_unit(unit):
            return re.sub(
                r'^(Mt|kt) (.*)/yr$',
                lambda m: '{} {}/yr'.format(
                    m.group(1),
                    var_name_in_units_map.get(m.group(2), m.group(2)),
                ),
                unit,
            )

        df = df.rename(rename_unit, level='unit')

        def emis_cat(var):
            if var.startswith('CO2'):
                return 'emis_co2'
            elif var in var_name_slcf:
                return 'emis_slcf'
            else:
                return 'emis_ghg'

        return {
            cat: df_cat.T
            for cat, df_cat in df.groupby(emis_cat, level='variable')
        }


def load_base_data_ar6_scenario(
    cfg: MCEConfig,
):
    definition_ref = SCENARIO_DEFINITION_REFERENCE_AR6
    return MCEBaseData.load_data(
        cfg,
        definition_ref,
    )


def create_model(
    reference_data: ReferenceData,
    ensemble_data: EnsembleData,
) -> MCEModel:
    input_store = reference_data.input_store

    forcing_model = ForcingModelAR6()

    forcing_model.set_scenario_reference(
        input_store,
    )

    forcing_model.aerosol_radiation_reference = reference_data.ari_ref
    forcing_model.aerosol_cloud_reference = reference_data.aci_ref

    forcing_model.aerosol_ensemble_data = ensemble_data.aerosol_ensemble_data
    """ not necessary, but set for consistency """

    forcing_model.selector_index = input_store.selector_index

    forcing_model.prescribed_erf = {
        k: input_store.get_var_index('erf', v)
        for k, v in {
            'land_use': 'Anthropogenic|Albedo Change', 
            'contrails': 'Anthropogenic|contrails',
            'solar': 'Natural|Solar',
            'volcanic': 'Natural|Volcanic',
        }.items()
    }

    gas_cycle_model = GasCycleModel(
        gases=reference_data.init_data.gases,
        Egap_df=reference_data.Egap_df,
    )

    model = MCEModel(
        ClimateModel(),
        forcing_model,
        CarbonCycleModel(),
        gas_cycle_model,
    )

    definition_ref = SCENARIO_DEFINITION_REFERENCE_AR6
    model.driver.scenario_configuration(definition_ref)

    if definition_ref.use_gas_cycle:
        model.driver.set_reference(reference_data.input_store)

    return model


def create_inputs(
    ar6_scenario_inputs: AR6ScenarioInputs,
    datain_ref: dict[str, pd.DataFrame],
):
    definition_ref = SCENARIO_DEFINITION_REFERENCE_AR6

    branch_year = definition_ref.branch_year
    datain = ar6_scenario_inputs.get_emis()
    datain_new = {}

    for k, df in datain_ref.items():
        if k not in datain:
            datain_new[k] = df.copy()

        else:
            df2 = datain[k]

            if k == 'emis_co2':
                """ Exclude CO2 (total), leaving CO2|FFI and CO2|AFOLU """
                df = df.drop(('CO2', 'Gt C/yr'), axis=1)

            if not df.columns.sort_values().equals(
                df2.columns.sort_values()
            ):
                raise ValueError('Variables do not match for {k}')

            if df2.index[0] != branch_year:
                raise ValueError(f'Unexpected start year {df2.index[0]}')

            datain_new[k] = pd.concat([
                df.loc[df.index < branch_year],
                df2.loc[df2.index >= branch_year, df.columns],
            ])

    input_store = ScenarioInputStore(datain_new)
    input_store.init_varlist(
        gascycle=definition_ref.use_gas_cycle,
    )

    d = asdict(definition_ref)
    d.update({
        'name': ar6_scenario_inputs.scenario_id,
        'input_scenario': ar6_scenario_inputs.scenario_id,
        'year_range': (branch_year, int(input_store.years[-1])),
    })
    definition = ScenarioDefinition(**d)

    return MCEInputs.from_scenario(
        definition,
        input_store,
    )


def create_inputs_ref(
    input_store_ref: ScenarioInputStore,
):
    definition_ref = SCENARIO_DEFINITION_REFERENCE_AR6

    return MCEInputs.from_scenario(
        definition_ref,
        input_store_ref,
    )


def make_ar6_scenario_experiments(
    ar6_scenarios: tuple[AR6Scenario, ...],
) -> list[MCEExperiment]:
    cfg = MCEConfig.ar6_scenario()
    base_data = load_base_data_ar6_scenario(cfg)

    experiments = []

    for scenario in ar6_scenarios:

        model=create_model(
            base_data.reference,
            base_data.ensemble,
        )

        ar6_scenario_inputs = AR6ScenarioInputs.from_iamc_timeseries(scenario)

        inputs = create_inputs(
            ar6_scenario_inputs,
            base_data.reference.input_store._datain,
        )

        model.driver.scenario_configuration(
            inputs.scenario_definition,
        )
        # model.driver.set_reference(inputs.input_store)
        """ Commented out because not necessary in this case """

        experiments.append(MCEExperiment(
            cfg=cfg,
            base_data=base_data,
            model=model,
            inputs=inputs,
            reporting=MCEReporting.default(),
        ))

    return experiments


@dataclass
class MCEAR6AdapterConfiguration:
    n_members: int | None
    testing_illustrative_member: int | None


def run_experiments(
    experiments: Sequence[MCEExperiment],
    configuration: MCEAR6AdapterConfiguration,
) -> tuple[OpenSCMRunnerOutput, ...]:

    ensemble_data = experiments[0].base_data.ensemble

    if configuration.testing_illustrative_member is not None:
        member_sequences = [
            int(ensemble_data.sequence_numbers[
                configuration.testing_illustrative_member
            ])
        ]
    else:
        member_sequences = ensemble_data.sequence_numbers[:configuration.n_members]

    member_ids = [
        f'{ensemble_data.ensemble_id}__seq_{member_seq:03d}'
        for member_seq in member_sequences
    ]

    results = []

    for experiment in experiments:
        member_results = [
            experiment.run_member(member_seq)
            for member_seq in member_sequences
        ]

        results.append(tuple(member_results))

    return tuple(
        OpenSCMRunnerOutput(
            members=tuple(
                EnsembleMemberResult.from_success(member_id, df)
                for member_id, df in zip(member_ids, member_results)
            )
        )
        for member_results in results
    )


@dataclass
class MCEAR6AdapterAR6Scenario:
    supported_output_variables: ClassVar[frozenset[str]] = frozenset(
        AR6_SUPPORTED_OUTPUT_VARIABLES
    )
    """Output variables this adapter can provide"""

    configuration: MCEAR6AdapterConfiguration
    """Configuration to run with"""

    def __call__(
        self,
        ar6_scenarios: tuple[AR6Scenario, ...],
        *,
        output_specs: OutputSpecs,
    ) -> tuple[OpenSCMRunnerOutput, ...]:
        """Run the experiments"""

        experiments = make_ar6_scenario_experiments(
            ar6_scenarios,
        )

        return run_experiments(experiments, configuration=self.configuration)

