"""
Integration tests of the SCM4OPT adapters: full ensemble and parallel running

These are slower than the unit tests.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd
import pytest

from openscm_runner import OutputSpecs, run_erf_driven_from_equilibrium
from openscm_runner.adapters.scm4opt_v4 import (
    SCM4OPTAdapterConfiguration,
    SCM4OPTAdapterERFDrivenFromEquilibrium,
)

pytest.importorskip("scm4opt.api")

pytestmark = pytest.mark.scm4opt_v4

YEARS = list(range(1850, 1900))


def run_erf(configuration: SCM4OPTAdapterConfiguration):
    erf = pd.DataFrame(
        [np.full(len(YEARS), 3.7)],
        index=pd.MultiIndex.from_tuples(
            [("a-model", "step", "Effective Radiative Forcing", "World", "W/m^2")],
            names=["model", "scenario", "variable", "region", "unit"],
        ),
        columns=YEARS,
    )
    return run_erf_driven_from_equilibrium(
        (erf,),
        adapters=(SCM4OPTAdapterERFDrivenFromEquilibrium(configuration=configuration),),
        output_specs=OutputSpecs(
            output_variables=("Surface Air Temperature Change", "Heat Uptake")
        ),
    )


@pytest.mark.slow
def test_full_ensemble():
    results = run_erf(SCM4OPTAdapterConfiguration())
    results.raise_if_any_failed()
    assert len(results[0].outputs[0].members) == 500


@pytest.mark.parametrize("n_workers", (1, 2))
def test_workers_and_executor_give_the_same_results(n_workers):
    serial = (
        run_erf(SCM4OPTAdapterConfiguration(testing_only_n_members=2))[0]
        .outputs[0]
        .as_df()
    )
    pool = (
        run_erf(SCM4OPTAdapterConfiguration(testing_only_n_members=2, n_workers=2))[0]
        .outputs[0]
        .as_df()
    )
    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        given = (
            run_erf(
                SCM4OPTAdapterConfiguration(testing_only_n_members=2, executor=executor)
            )[0]
            .outputs[0]
            .as_df()
        )

    pd.testing.assert_frame_equal(serial, pool)
    pd.testing.assert_frame_equal(serial, given)
