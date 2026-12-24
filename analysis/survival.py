"""Kaplan-Meier survival curves and the log-rank test, in plain Python.

Written by Claude (session 21). No dependency: both methods are short, and
writing them out means every number in the paper can be traced to a few
lines of code. tests/test_survival.py checks them against the classic
Freireich et al. (1963) leukaemia data, whose answers are in every textbook.

Vocabulary:
  duration   time from a leak first being seen to its "end" (days)
  event      1 if the end was a FIX, 0 if CENSORED: we stopped watching
             before a fix (the repo died, or the data ends). Censored leaks
             still count -- they say "not fixed for at least this long".
  survival   S(t) = probability a leak is still unfixed after t days
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class KMRow:
    time: float
    at_risk: int        # leaks still being watched just before `time`
    events: int         # fixes at exactly `time`
    censored: int       # stopped watching at exactly `time`
    survival: float     # S(time), after this time's fixes
    std_err: float      # Greenwood's standard error of S(time)


def kaplan_meier(durations: list[float], events: list[int]) -> list[KMRow]:
    """The Kaplan-Meier estimate, one row per distinct time with a fix or censoring.

    At each fix time t:  S(t) = S(previous) * (1 - fixes_at_t / at_risk_at_t).
    Something censored at t is still at risk at t (the usual convention:
    censoring happens just after that time's events).
    """
    if len(durations) != len(events):
        raise ValueError("durations and events differ in length")
    pairs = sorted(zip(durations, events))
    rows: list[KMRow] = []
    at_risk = len(pairs)
    s, greenwood_sum = 1.0, 0.0
    i = 0
    while i < len(pairs):
        t = pairs[i][0]
        d = c = 0
        while i < len(pairs) and pairs[i][0] == t:
            d += pairs[i][1] == 1
            c += pairs[i][1] == 0
            i += 1
        if d:
            s *= 1 - d / at_risk
            if at_risk > d:
                greenwood_sum += d / (at_risk * (at_risk - d))
        rows.append(KMRow(t, at_risk, d, c, s, s * math.sqrt(greenwood_sum)))
        at_risk -= d + c
    return rows


def survival_at(rows: list[KMRow], t: float) -> float:
    """S(t): the curve is a step function, flat between rows."""
    s = 1.0
    for row in rows:
        if row.time > t:
            break
        s = row.survival
    return s


def median_survival(rows: list[KMRow]) -> float | None:
    """First time S drops to 0.5 or below. None = not reached yet."""
    for row in rows:
        if row.survival <= 0.5:
            return row.time
    return None


def logrank(durations_a, events_a, durations_b, events_b) -> tuple[float, float]:
    """Log-rank test of two survival curves. Returns (chi-square, p-value).

    At every fix time, compare how many fixes group A had with how many it
    would have had if both groups fixed at the same rate. Sum over times.
    """
    data = [(t, e, 0) for t, e in zip(durations_a, events_a)] + \
           [(t, e, 1) for t, e in zip(durations_b, events_b)]
    times = sorted({t for t, e, _ in data if e == 1})
    observed_a = expected_a = variance = 0.0
    for t in times:
        n_a = sum(1 for d, _, g in data if g == 0 and d >= t)
        n_b = sum(1 for d, _, g in data if g == 1 and d >= t)
        d_a = sum(1 for d, e, g in data if g == 0 and d == t and e == 1)
        d_b = sum(1 for d, e, g in data if g == 1 and d == t and e == 1)
        n, d = n_a + n_b, d_a + d_b
        if n < 2:
            continue
        observed_a += d_a
        expected_a += d * n_a / n
        variance += d * (n_a / n) * (1 - n_a / n) * (n - d) / (n - 1)
    if variance == 0:
        return 0.0, 1.0
    chi2 = (observed_a - expected_a) ** 2 / variance
    return chi2, math.erfc(math.sqrt(chi2 / 2))   # chi-square, 1 df
