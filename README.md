# AV Fleet Metrics Warehouse

[![CI](https://github.com/Reticent-j/av-fleet-metrics-warehouse/actions/workflows/ci.yml/badge.svg)](https://github.com/Reticent-j/av-fleet-metrics-warehouse/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![DuckDB](https://img.shields.io/badge/warehouse-DuckDB-yellow)

**A star-schema warehouse, a SQL metrics layer and an uncertainty-aware dashboard for an
autonomous delivery fleet: from raw ingestion to "should we act on this number?"**

> Part 1 of a four-part series on data science for autonomous-vehicle operations
> 1. **Fleet metrics warehouse**: defining and monitoring operating metrics *(this repo)*
> 2. [Release causal impact](https://github.com/Reticent-j/av-release-causal-impact): did a software release actually reduce events?
> 3. [Sceneset risk evaluation](https://github.com/Reticent-j/av-sceneset-risk-evaluation): estimating real-world risk from simulation scenesets
> 4. [Perception evaluation](https://github.com/Reticent-j/av-perception-eval): slice-level detector evaluation with honest uncertainty

---

## The problem

An AV operations team needs a small set of trusted numbers: how often the vehicles
disengage, whether a new software release helped, which depot or vehicle needs
attention. Getting those numbers right means getting four things right:

1. **Data you can trust.** Raw logs arrive duplicated, orphaned and clock-skewed.
2. **Metric definitions that don't lie.** Exposure-normalized rates, no join fan-out, one
   owner definition.
3. **Fair comparisons.** A release that shipped into rainy season shouldn't look worse
   for it.
4. **Honest uncertainty.** Safety events are rare, so most week-over-week "changes" are
   noise.

All data is **simulated** from a known multiplicative Poisson model (6 depots, 62
vehicles, 26 weeks, ~66k trips). Because the ground truth is known, every method here
is *validated against it*, not just run.

## Headline results

| | |
|---|---|
| Autonomous miles / trips | **432,013 mi** over **65,724** trips |
| Miles per safety disengagement | **1,946** (95% exact CI 1,706–2,230; 222 events) |
| Data quality | **8/8** checks pass; **125** corrupted raw records quarantined with a reason, zero silently dropped |
| Release comparison validity | Standardized 95% CIs cover the simulation's true effect in **12/12** release × event comparisons |
| Regression caught | R2026.03 raised non-safety disengagements **1.33×** (95% CI 1.16–1.53; truth 1.25×) while improving safety |
| Vehicle watchlist | Flags exactly the one vehicle with an injected sensor fault (P = 96%), and no false flags among 61 others |

**The most important finding is a negative one.** R2026.04 truly cut safety
disengagements by 35%, yet the data says 0.96× (95% CI 0.63–1.44). That isn't a bug: at
about 50 safety events per release, the comparison is badly underpowered. Detecting a 35%
improvement at 80% power needs **~191k miles per arm (≈11 fleet-weeks)**, while hard
brakes need only ~4.5k. So the recommended release decision framework uses leading
indicators (hard brakes, remote assists) to gate releases and a control chart to
monitor safety events. It doesn't pretend a 50-event comparison is decisive.

## Architecture

```mermaid
flowchart LR
    A[Raw CSV landing zone<br/>trips · events · installs] -->|explicit types| B[(raw schema)]
    B --> C[staging<br/>dedupe · quarantine · ASOF release join]
    C --> D[(marts: star schema<br/>PK / FK / CHECK enforced)]
    D --> E{{8 SQL data-quality checks<br/>fail the build on any violation}}
    D --> F[SQL metrics layer<br/>GROUPING SETS · windows]
    F --> G[stats.py<br/>exact CIs · standardization · EB]
    G --> H[Figures + interactive dashboard]
    D --> I[LookML model<br/>tested against the schema]
```

**Star schema** (`sql/marts/01_schema.sql`): `fct_trip` (exposure grain) and `fct_event`
(one row per event), with `dim_vehicle`, `dim_depot`, `dim_release` and `dim_date`. Keys
and domains are *enforced*, not just documented; the tests insert bad rows and expect the
database to reject them.

**Release attribution** isn't stamped on trips upstream. Staging derives it with a
DuckDB `ASOF JOIN` against each vehicle's install history, and a test re-derives it with
`pandas.merge_asof` and requires every trip to match.

## Findings

### 1. Release comparisons need mix standardization, and still have limits

![Release comparison](reports/figures/release_ratios.png)

Crude rate ratios (orange) mix the release effect with whatever else changed: seasonal
rain, a new Seattle depot, G3 hardware joining the fleet. The **directly standardized**
ratios (blue) compare releases on a shared depot × hardware × weather × time-of-day mix.
The Fay–Feuer intervals cover the true effect (black ticks) in all 12 comparisons. The
safety panel shows the power problem: every safety interval spans both "35% better" and
"40% worse".

### 2. The fleet safety rate is in statistical control

![Weekly u-chart](reports/figures/weekly_control_chart.png)

Weekly safety rates swing from 0.07 to 0.82 per 1k miles, which looks alarming in a raw
weekly table. None of it is signal: no week breaches the per-week 3σ u-chart limits, and
there's no run of 8 on one side of the center. The chart turns "should we escalate this
week?" into a rule instead of a judgment call. Unit tests show the run rule catches a
small sustained shift that no single point would trip.

### 3. Depots: one league table, mostly noise

![Depot funnel plot](reports/figures/depot_funnel.png)

Seattle has the highest rate (0.77 per 1k mi) but also the least exposure, and it sits
inside the 95% funnel. No depot is outside the 99.8% limits. Mountain View falls just
below the lower 95% limit, consistent with its easier operating domain: a "watch", not
an "investigate". A ranked bar chart of
these six rates would have sent someone to "fix" Seattle.

### 4. Operating domain drives risk, and some cells have no information

![ODD heatmap](reports/figures/odd_heatmap.png)

Rain nearly doubles the daytime safety-disengagement rate (0.42 → 0.78 per 1k mi), and
night driving does the same in clear weather. Fog at dusk and night has only about 1.2k
miles each, so those cells are greyed out rather than shown as a reassuring "0.00". Zero
events over 1.2k miles has an exact 95% upper bound above 3 per 1k mi, which is higher
than any other cell's upper bound.

### 5. Vehicle watchlist: shrinkage separates faults from noise

![Vehicle shrinkage](reports/figures/vehicle_shrinkage.png)

Raw 28-day rates rank low-mileage vehicles as outliers by chance. Gamma–Poisson
empirical Bayes pulls each estimate toward the fleet rate in proportion to how little
exposure backs it. The one vehicle with a real (injected) fault keeps a high posterior
(24.3 per 1k mi, P(rate > 1.5× fleet) = 96%) and is the only one flagged.

## Interactive dashboard

`reports/dashboard.html` is a self-contained Plotly dashboard. It has KPI tiles, a
weekly trend with an event-type selector and exact CI bands, the release forest plot,
the depot funnel and ODD heatmap with hover details, the vehicle watchlist, and a live
data-quality panel. Download it and open it in a browser. The `lookml/` folder holds the
same model as a Looker project: an explore with symmetric-aggregate-safe joins, and
measures matching the [metric spec](docs/metric_definitions.md).

## Methods at a glance

| Question | Method | Where |
|---|---|---|
| Is a single rate's uncertainty right for rare events? | Exact Garwood Poisson interval (tested: coverage ≥ 95% computed exactly, no simulation) | `stats.poisson_rate_ci` |
| Are two rates different? | Exact conditional binomial test and CI for the rate ratio | `stats.rate_ratio_test` |
| Fair release comparison | Direct standardization on common support, Fay–Feuer gamma CI | `stats.standardized_rate_ratio` |
| How many miles would we need? | Wald power for a log rate ratio (validated by simulation) | `stats.required_exposure_per_arm` |
| Is this week or depot unusual? | u-chart with run rule; exact-Poisson funnel limits | `stats.u_chart`, `stats.funnel_limits` |
| Which vehicles are really worse? | Gamma–Poisson empirical Bayes (Clayton–Kaldor prior) | `stats.empirical_bayes_rates` |

## Reproduce

```bash
uv sync                # Python 3.12, locked dependencies
uv run fleetmetrics    # simulate -> warehouse -> checks -> metrics -> figures -> dashboard (~3 s)
uv run pytest          # 36 tests
```

CI rebuilds everything from scratch on every push and checks that the headline numbers in
`reports/summary.json` reproduce (`scripts/compare_summary.py`: exact for counts and
verdicts, to 0.005 for rates). The numbers in this README are the ones CI reproduces.

```
sql/
  00_raw.sql              landing zone with explicit types
  staging/                dedupe, quarantine, ASOF release attribution
  marts/                  star schema DDL (PK/FK/CHECK) + load
  checks/                 8 data-quality checks (each returns violating rows)
  metrics/                weekly GROUPING SETS rollup, standardization strata, rolling 28d windows
lookml/                   Looker model + views (tested against the DuckDB schema)
src/fleetmetrics/
  simulate.py             ground-truth fleet simulator with documented corruption
  warehouse.py            build + check runner
  stats.py                inference for rates
  analysis.py             decision tables
  figures.py, dashboard.py
docs/metric_definitions.md  the metric spec
tests/                    stats, warehouse integrity, LookML, end-to-end
```

## Limitations and what changes with real data

- **Event independence.** The simulator has mild vehicle-level overdispersion, which
  exact Poisson intervals ignore. On real data I'd check dispersion first and move to
  negative-binomial or cluster-robust intervals where it matters (Part 2 does this).
- **Severity.** All safety disengagements are treated alike. Real triage would weight by
  severity or counterfactual collision risk.
- **Standardization strata** are chosen a priori. With more dimensions, a Poisson GLM with
  an exposure offset (Part 2) scales better than cell-based standardization.
- **Dashboards.** The Plotly page stands in for Looker, so the LookML is checked for
  schema and reference integrity rather than rendered in a Looker instance.
