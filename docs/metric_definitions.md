# Metric definitions

Each metric has one owner definition. The SQL in `sql/metrics/` and the LookML in `lookml/`
implement exactly these definitions. If the two ever disagree, the spec here wins and
the code has a bug.

## Conventions

- **Exposure is autonomous miles** (`fct_trip.autonomous_mi`), not total miles. Manual
  depot moves can't produce autonomy events, so counting them would dilute every rate.
- **Rates are per 1,000 autonomous miles.** "Miles per X" is the reciprocal, used only
  for headline communication. Its CI is the reciprocal of the rate CI, with the bounds
  swapped.
- **Every rate ships with an interval.** Single rates use the exact Garwood Poisson
  interval. Ratios of rates use the exact conditional (binomial) interval. Standardized
  rates use the Fay–Feuer gamma interval.
- **Exposure and events are aggregated separately**, then joined at the reporting
  grain. Summing miles after joining events to trips counts a trip's miles once per
  event (fan-out).
- **The reporting week** runs Monday–Sunday (`dim_date.week_start`). Times are depot-local.

## Primary metrics

| Metric | Definition | Grain | Guardrail / caveat |
|---|---|---|---|
| **Safety disengagement rate** | `count(event_type = 'safety_disengagement') / autonomous_mi × 1000` | week × depot, release, ODD stratum | Rare (≈0.5 per 1k mi). Week-over-week moves are mostly noise; read it through the u-chart, never raw. |
| **Miles per safety disengagement (MPSD)** | `autonomous_mi / safety_disengagements` | fleet, period | Headline only. With zero events it is undefined, never "infinite". |
| **Non-safety disengagement rate** | `count(event_type = 'nonsafety_disengagement') / autonomous_mi × 1000` | as above | Moves with ODD expansion; compare releases only after standardization. |
| **Remote-assist rate** | `count(event_type = 'remote_assist') / autonomous_mi × 1000` | as above | An operating-cost driver (staffing for remote ops). |
| **Hard-brake rate** | `count(event_type = 'hard_brake') / autonomous_mi × 1000` | as above | A leading indicator: about 50× more frequent than safety events, so the first place a regression shows. |
| **Trip completion rate** | `count(status = 'completed') / count(*)` | week × depot | The customer-facing outcome. Aborts after a safety disengagement count against it. |
| **Autonomy share** | `sum(autonomous_mi) / sum(distance_mi)` | week × depot | A sudden drop usually means a mode-logging bug, not behaviour. |
| **Vehicle intervention rate (28d)** | `(safety + non-safety disengagements + remote assists) over trailing 28 calendar days / autonomous_mi × 1000`, empirical-Bayes shrunk | vehicle | Safety events alone are too sparse per vehicle (≈0.6 a month), so the health metric pools every human intervention. Flag when P(rate > 1.5× fleet) > 0.8. |

## Release comparisons

A release is compared with the baseline (`R2026.01`) on a **directly standardized rate**.
Strata are depot × hardware generation × weather × time of day. Only strata both releases
drove in (common support) are used, and they are weighted by pooled exposure. This stops a
release that shipped into rainy season, into a harder depot, or alongside new hardware
from being credited or penalised for its exposure mix. The share of miles inside the
common support is reported next to every ratio.

Releases deliberately aren't compared on safety disengagements alone. At this fleet's
volume, detecting a 35% improvement at 80% power needs about 191k miles per arm (≈11
fleet-weeks). Leading indicators (hard brakes, remote assists) carry the release decision.
Safety events are monitored with a control chart. See `reports/tables/power.csv`.

## Statistical monitoring

| Monitor | Method | Signal |
|---|---|---|
| Fleet weekly safety rate | Shewhart u-chart, per-week 3σ limits | Point outside limits, or 8 consecutive weeks on one side of center |
| Depot comparison | Funnel plot around the fleet rate, 95% and 99.8% exact limits | Outside 99.8% means investigate; outside 95% means watch |
| Vehicle health | Gamma–Poisson empirical Bayes (Clayton–Kaldor prior) | P(rate > 1.5× fleet) > 0.8 |

## Data quality contract

Every check lives in `sql/checks/` and returns violating rows, so an empty result means
pass. A non-empty result fails the build (`DataQualityError`). Rejected raw records are
quarantined with a reason in `staging.trip_rejects` and `staging.event_rejects`, never
dropped silently. `reconciliation_raw_to_marts` proves that every distinct raw record is
either loaded or quarantined.
