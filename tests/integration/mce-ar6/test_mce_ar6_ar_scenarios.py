from pathlib import Path

import numpy as np
import pandas as pd

from openscm_runner import run_ar6_scenarios
from openscm_runner.output_specs import OutputSpecs

from openscm_runner.adapters.mce.base import MCEConfig
from openscm_runner.adapters.mce.ar_scenarios import (
    MCEAR6AdapterConfiguration,
    MCEAR6AdapterAR6Scenario,
)

from mce.util.hdf5 import HDF5Store


TEST_DATA_DIR = Path('.').resolve().parents[1] / 'test-data'


def load_ar6_scenario(scenario_id: str) -> pd.DataFrame:
    """Load the test AR6 scenario"""
    stem = scenario_id
    out = pd.read_csv(
        TEST_DATA_DIR / "ar6-scenarios" / f"{stem}.csv"
    ).set_index(["model", "scenario", "region", "variable", "unit"])
    out.columns = out.columns.astype(int)

    return out


def test_ar6_scenarios_run() -> None:

    scenario_ids = [
        'ar6-aim-cge-2-2-en-npi2020-900f',
        'ar6-gcam-5-3-ngfs2-current-policies',
    ]
    ar_scenarios = [
        load_ar6_scenario(scenario_id)
        for scenario_id in scenario_ids
    ]

    output_specs = OutputSpecs(
        output_variables=(
            "Surface Air Temperature Change",
            "Effective Radiative Forcing",
        )
    )

    configuration = MCEAR6AdapterConfiguration(
        n_members=None,
        testing_illustrative_member=57, # A representative member
    )

    results = run_ar6_scenarios(
        tuple(ar_scenarios),
        adapters=(
            MCEAR6AdapterAR6Scenario(
                configuration=configuration,
            ),
        ),
        output_specs=output_specs,
    )

    #
    # Validation
    #
    store = HDF5Store('results_reference.h5')

    cfg = MCEConfig.ar6_scenario()
    group_path = cfg.ensemble_id
    df_ref = store.load(group_path)

    with store.open(mode='r') as hm:
        group = hm.h5[cfg.ensemble_id]
        testing_illustrative_member = group.attrs['testing_illustrative_member']
        reference_id = group.attrs['reference_id']

    assert configuration.testing_illustrative_member == testing_illustrative_member 
    assert cfg.reference_id == reference_id

    for scenario_id, outputs, (name, df) in zip(
        scenario_ids,
        results[0].outputs,
        df_ref.groupby('scenario'),
    ):
        df_wide = outputs.as_df()
        df_wide_ref = df.droplevel('scenario')

        assert scenario_id == name
        assert df_wide.index.equals(df_wide_ref.index) == True
        assert df_wide.columns.equals(df_wide_ref.columns) == True
        assert np.allclose(df_wide, df_wide_ref) == True
