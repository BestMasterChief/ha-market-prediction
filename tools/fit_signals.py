"""Reproduce the frozen sign coefficients from a table of past daily features.

Pass CSV files with the columns date, outcome and each named percentage feature.
Never include evaluation-period rows. Dates must be unique and chronological.
"""

import argparse
import pprint
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd


def fit(table, last_date):
    if not table.index.is_unique or not table.index.is_monotonic_increasing:
        raise ValueError("Dates must be unique and chronological")
    if not len(table) or table.index.max().date() > last_date:
        raise ValueError("No data or dates after training cutoff")
    t = table.replace([np.inf, -np.inf], np.nan).dropna(subset=["outcome"]).tail(360)
    if len(t) < 90 or not t.drop(columns="outcome").count().ge(60).all():
        raise ValueError("Insufficient training observations")
    x = t.drop(columns="outcome").clip(-4, 4)
    mu = x.mean()
    sd = x.std().clip(lower=0.08)
    z = ((x - mu) / sd).clip(-4, 4).fillna(0)
    a = np.column_stack([np.ones(len(t)), z.to_numpy()])
    penalty = np.diag([1] + [70] * x.shape[1])
    beta = np.linalg.solve(a.T @ a + penalty, a.T @ np.sign(t.outcome.to_numpy()))
    return (
        len(t),
        round(float(beta[0]), 10),
        {
            name: tuple(round(float(v), 10) for v in (mu[name], sd[name], w))
            for name, w in zip(x.columns, beta[1:], strict=True)
        },
    )


def render(models, last_date):
    return (
        '"""Frozen sign regressions. Regenerate offline with tools/fit_signals.py."""\n\n'
        + f'TRAINED_THROUGH = "{last_date.isoformat()}"\n'
        + "# Count, intercept, then feature -> (mean, scale, coefficient).\n"
        + "FITS = "
        + pprint.pformat(models, sort_dicts=True, width=88)
        + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    models = {}
    for name in ["uk", "uk_early", "sp", "silver", "oil"]:
        data = pd.read_csv(
            args.folder / (name + ".csv"), index_col="date", parse_dates=["date"]
        )
        models[name] = fit(data, args.through)
    print(render(models, args.through), end="")
