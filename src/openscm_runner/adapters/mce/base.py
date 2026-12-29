from collections.abc import Sequence
from numbers import Number
from dataclasses import dataclass

from pathlib import Path

import pandas as pd
import yaml

from mce.model import MCEModel
from mce.scenario.definition import ScenarioDefinition
from mce.driver.base import ModelOutputs
from mce.driver.climate import ClimateInputData
from mce.driver.climate_carbon import CarbonCycleInputProvider
from mce.rcmip3.scenario import ScenarioInputStore
from mce.adapter.data import EnsembleData, ReferenceData


PATH_REPORTING_VARIABLES = Path(__file__).parent / 'variables.yaml'

# from magicc_ar6.naming import (
#     OUTPUT_VARIABLES,
# )
MAGICC_OUTPUT_VARIABLES: dict[str, str] = {
    "Surface Air Temperature Change": "DAT_SURFACE_TEMP",
    "Effective Radiative Forcing": "DAT_TOTAL_INCLVOLCANIC_ERF",
    "Effective Radiative Forcing|Anthropogenic": "DAT_TOTAL_ANTHRO_ERF",
    "Effective Radiative Forcing|CO2": "DAT_CO2_ERF",
    "Effective Radiative Forcing|CH4": "DAT_CH4_ERF",
    "Effective Radiative Forcing|N2O": "DAT_N2O_ERF",
    "Effective Radiative Forcing|F-Gases": "DAT_FGASSUM_ERF",
    "Effective Radiative Forcing|Montreal Protocol Halogen Gases": "DAT_MHALOSUM_ERF",
    "Effective Radiative Forcing|Aerosols": "DAT_AEROSOL_ERF",
    "Effective Radiative Forcing|Tropospheric Ozone": "DAT_TROPOZ_ERF",
    "Effective Radiative Forcing|Stratospheric Ozone": "DAT_STRATOZ_ERF",
    "Effective Radiative Forcing|Land-use Change": "DAT_LANDUSE_ERF",
    "Effective Radiative Forcing|Solar": "DAT_SOLAR_ERF",
    "Effective Radiative Forcing|Volcanic": "DAT_VOLCANIC_ANNUAL_ERF",
    "Atmospheric Concentrations|CO2": "DAT_CO2_CONC",
    "Atmospheric Concentrations|CH4": "DAT_CH4_CONC",
    "Atmospheric Concentrations|N2O": "DAT_N2O_CONC",
    "Heat Uptake": "DAT_HEATUPTAKE_EBALANCE_TOTAL",
}

@dataclass
class MCEReporting:
    reporting_variables: dict[str, dict]

    @classmethod
    def default(cls) -> 'MCEReporting':
        path = PATH_REPORTING_VARIABLES
        reporting_variables = yaml.safe_load(path.read_text())

        return cls(
            reporting_variables=reporting_variables,
        )

    def get_timeseries(
        self,
        df: pd.DataFrame,
    ) -> pd.DataFrame:
        df = df.droplevel(axis=1, level=1)

        out = {}
        token_ops = [
            '+', '-', '*', '/', '//', '%', '**', 'neg', 'abs',
        ]

        for k, v in self.reporting_variables.items():
            token_vars = [token for token in v['expression'] if token not in token_ops]

            for var in token_vars:
                if var not in df:
                    break
            else:
                out[(k, v['unit'])] = self._eval_rpn(df, v['expression'])

        return pd.concat({
            'World': pd.DataFrame(out).rename_axis(('variable', 'unit'), axis=1).T
        }, names=['region'])

    def _eval_rpn(
        self,
        df: pd.DataFrame,
        tokens: Sequence[str | Number],
    ) -> pd.Series:
        """
        Evaluate a reverse-polish-notation expression on the reporting DataFrame.

        Parameters
        ----------
        tokens
            RPN tokens. Column names are specified as strings,
            constants as numbers, and operators as strings.

        Returns
        -------
        pd.Series
            Result of the expression.
        """
        stack = []

        binary_ops = {
            '+': lambda a, b: a + b,
            '-': lambda a, b: a - b,
            '*': lambda a, b: a * b,
            '/': lambda a, b: a / b,
            '//': lambda a, b: a // b,
            '%': lambda a, b: a % b,
            '**': lambda a, b: a**b,
        }

        unary_ops = {
            'neg': lambda a: -a,
            'abs': lambda a: abs(a),
        }

        for token in tokens:
            if isinstance(token, Number):
                stack.append(token)

            elif isinstance(token, str):
                if token in binary_ops:
                    if len(stack) < 2:
                        raise ValueError(
                            f"Insufficient operands for operator '{token}'"
                        )

                    b = stack.pop()
                    a = stack.pop()
                    stack.append(binary_ops[token](a, b))

                elif token in unary_ops:
                    if not stack:
                        raise ValueError(
                            f"Insufficient operands for operator '{token}'"
                        )

                    a = stack.pop()
                    stack.append(unary_ops[token](a))

                else:
                    stack.append(df[token])

            else:
                raise TypeError(
                    f'Unsupported token type: {type(token).__name__}'
                )

        if len(stack) != 1:
            raise ValueError(
                f'Expression did not reduce to a single value. '
                f'Stack size = {len(stack)}'
            )

        result = stack[0]

        if not isinstance(result, pd.Series):
            result = pd.Series(result, index=df.index)

        return result

@dataclass
class MCEConfig:
    ensemble_id: str
    reference_id: str

    @classmethod
    def ar6_scenario(cls):
        return cls(
            ensemble_id = 'rcmip3_rev8_ssp245',
            reference_id = 'ssp245',
        )


@dataclass
class MCEBaseData:
    ensemble: EnsembleData
    reference: ReferenceData
    scenario_definition: ScenarioDefinition

    @classmethod
    def load_data(
        cls,
        cfg: MCEConfig,
        scenario_definition: ScenarioDefinition,
    ) -> 'MCEBaseData':
        return cls(
            ensemble=EnsembleData.from_file(cfg.ensemble_id),
            reference=ReferenceData.from_file(
                cfg.reference_id,
                gascycle=scenario_definition.use_gas_cycle,
            ),
            scenario_definition=scenario_definition,
        )


@dataclass
class MCEInputs:
    climate_inputs: ClimateInputData
    carbon_inputs: CarbonCycleInputProvider
    scenario_definition: ScenarioDefinition
    input_store: ScenarioInputStore

    @classmethod
    def from_scenario(
        cls,
        definition: ScenarioDefinition,
        input_store: ScenarioInputStore,
    ) -> 'MCEInputs':
        climate_inputs = ClimateInputData.from_scenario(
            input_store,
            definition,
        )

        if (
            definition.year_ecum_base is not None
            and definition.year_ecum_base > input_store.years[0]
        ):
            vk = input_store.search_variable(
                category='ecum_co2',
                variable='CO2|AFOLU',
            )
            ecum_co2_afolu_base = input_store.get(
                vk,
                years=definition.year_ecum_base - 1,
            )[0][0]

        else:
            ecum_co2_afolu_base = 0.

        carbon_inputs = CarbonCycleInputProvider(
            input_store,
            definition.year_range,
            definition.c_driven,
            ecum_co2_afolu_base,
        )

        return cls(
            climate_inputs=climate_inputs,
            carbon_inputs=carbon_inputs,
            scenario_definition=definition,
            input_store=input_store,
        )


@dataclass
class MCEExperiment:
    cfg: MCEConfig
    base_data: MCEBaseData
    model: MCEModel
    inputs: MCEInputs
    reporting: MCEReporting

    def run_member(
        self,
        member_seq: int,
    ) -> ModelOutputs:
        ensemble_data = self.base_data.ensemble
        reference_data = self.base_data.reference

        parameter_member = ensemble_data.get_parameter_member(member_seq)
        self.model.driver.set_member(parameter_member)

        init_climate = reference_data.init_data.climate[member_seq]
        init_carbon_cycle = reference_data.init_data.carbon_cycle[member_seq]
        init_gas_cycle = reference_data.init_data.gas_cycle[member_seq]

        outputs = self.model.driver.run(
            init_climate,
            init_carbon_cycle,
            init_gas_cycle,
            self.inputs.climate_inputs,
            self.inputs.carbon_inputs,
        )

        self.model.driver.postproc(
            outputs,
            self.inputs.input_store,
            self.inputs.carbon_inputs,
        )

        df = pd.DataFrame({
            (k.name, k.unit): v
            for k, v in outputs.reporting.items()
        }, index=self.inputs.climate_inputs.years)

        return self.reporting.get_timeseries(df)


