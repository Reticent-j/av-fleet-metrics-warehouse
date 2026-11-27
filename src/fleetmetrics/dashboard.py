"""Interactive operations dashboard rendered to a single static HTML file (Plotly)."""

from __future__ import annotations

import html
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs_version
from plotly.subplots import make_subplots

from fleetmetrics import stats
from fleetmetrics.analysis import EVENT_COLUMNS, EVENT_LABELS
from fleetmetrics.plotting import GRID, INK, INK_2, MUTED, SEQ_BLUE, SERIES, STATUS, SURFACE

FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"


def _layout(fig: go.Figure, title: str, height: int = 380) -> go.Figure:
    fig.update_layout(
        title={"text": title, "x": 0.01, "font": {"size": 15, "color": INK}},
        height=height,
        margin={"l": 60, "r": 20, "t": 60, "b": 50},
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font={"family": FONT, "color": INK_2, "size": 12},
        hoverlabel={"font": {"family": FONT}},
        legend={"orientation": "h", "y": -0.18},
    )
    fig.update_xaxes(gridcolor=GRID, linecolor=MUTED, zeroline=False)
    fig.update_yaxes(gridcolor=GRID, linecolor=MUTED, zeroline=False)
    return fig


def weekly_trend(weekly: pd.DataFrame) -> go.Figure:
    fleet = weekly[weekly["depot_id"] == "FLEET"]
    x = pd.to_datetime(fleet["week_start"])
    fig = go.Figure()
    for i, (event, col) in enumerate(EVENT_COLUMNS.items()):
        rate, lo, hi = stats.poisson_rate_ci(fleet[col], fleet["autonomous_mi"] / 1000)
        visible = i == 0
        fig.add_trace(
            go.Scatter(
                x=np.concatenate([x, x[::-1]]),
                y=np.concatenate([hi, lo[::-1]]),
                fill="toself",
                fillcolor="rgba(42,120,214,0.15)",
                line={"width": 0},
                hoverinfo="skip",
                name="95% exact CI",
                visible=visible,
                showlegend=True,
            )
        )
        fig.add_trace(
            go.Scatter(
                x=x,
                y=rate,
                mode="lines+markers",
                line={"color": SERIES[0], "width": 2},
                marker={"size": 7},
                name=EVENT_LABELS[event],
                visible=visible,
                customdata=np.stack([fleet[col], fleet["autonomous_mi"], lo, hi], axis=1),
                hovertemplate=(
                    "Week of %{x|%b %d}<br>%{y:.2f} per 1k mi (95% CI %{customdata[2]:.2f}"
                    "–%{customdata[3]:.2f})<br>%{customdata[0]:.0f} events over "
                    "%{customdata[1]:,.0f} mi<extra></extra>"
                ),
            )
        )
    buttons = []
    for i, event in enumerate(EVENT_COLUMNS):
        vis = [False] * (2 * len(EVENT_COLUMNS))
        vis[2 * i] = vis[2 * i + 1] = True
        buttons.append(
            {"label": EVENT_LABELS[event], "method": "update", "args": [{"visible": vis}]}
        )
    fig.update_layout(
        updatemenus=[
            {
                "buttons": buttons,
                "x": 1,
                "xanchor": "right",
                "y": 1.18,
                "bgcolor": SURFACE,
                "bordercolor": GRID,
                "font": {"color": INK},
            }
        ]
    )
    fig.update_yaxes(title="Events per 1k autonomous mi", rangemode="tozero")
    return _layout(fig, "Fleet event rate, weekly")


def release_forest(comparison: pd.DataFrame) -> go.Figure:
    fig = make_subplots(
        rows=1, cols=4, shared_yaxes=True, subplot_titles=[EVENT_LABELS[e] for e in EVENT_COLUMNS]
    )
    for c, event in enumerate(EVENT_COLUMNS, start=1):
        d = comparison[comparison["event_type"] == event]
        fig.add_trace(
            go.Scatter(
                x=d["std_ratio"],
                y=d["release_id"],
                mode="markers",
                marker={"color": SERIES[0], "size": 9},
                error_x={
                    "type": "data",
                    "symmetric": False,
                    "array": d["std_upper"] - d["std_ratio"],
                    "arrayminus": d["std_ratio"] - d["std_lower"],
                    "color": SERIES[0],
                    "thickness": 2,
                    "width": 0,
                },
                name="Standardized ratio",
                showlegend=c == 1,
                customdata=np.stack([d["std_lower"], d["std_upper"], d["events"]], axis=1),
                hovertemplate=(
                    "%{y}: %{x:.2f}× (95% CI %{customdata[0]:.2f}–%{customdata[1]:.2f})"
                    "<br>%{customdata[2]:.0f} events<extra></extra>"
                ),
            ),
            row=1,
            col=c,
        )
        fig.add_vline(x=1, line={"color": MUTED, "width": 1}, row=1, col=c)
        fig.update_xaxes(type="log", tickvals=[0.5, 0.7, 1, 1.4, 2], row=1, col=c)
    fig.update_yaxes(autorange="reversed")
    _layout(fig, "Release vs R2026.01, standardized to a common operating mix", height=340)
    fig.update_annotations(font={"size": 12, "color": INK_2})
    return fig


def funnel(funnel_df: pd.DataFrame) -> go.Figure:
    target = funnel_df["target_per_1k_mi"].iloc[0] / 1000
    grid = np.linspace(
        funnel_df["autonomous_mi"].min() * 0.6, funnel_df["autonomous_mi"].max() * 1.2, 200
    )
    fig = go.Figure()
    for level, color, name in [(0.95, MUTED, "95% limits"), (0.998, INK_2, "99.8% limits")]:
        lo, hi = stats.funnel_limits(target, grid, level)
        fig.add_trace(
            go.Scatter(
                x=grid, y=1000 * hi, line={"color": color, "width": 1}, name=name, hoverinfo="skip"
            )
        )
        fig.add_trace(
            go.Scatter(
                x=grid,
                y=1000 * lo,
                line={"color": color, "width": 1},
                showlegend=False,
                hoverinfo="skip",
            )
        )
    colors = [STATUS["critical"] if "99.8" in s else SERIES[0] for s in funnel_df["status"]]
    fig.add_trace(
        go.Scatter(
            x=funnel_df["autonomous_mi"],
            y=funnel_df["rate_per_1k_mi"],
            mode="markers+text",
            text=funnel_df["depot_id"].str.replace("DEP-", ""),
            textposition="top right",
            marker={"color": colors, "size": 12, "line": {"color": SURFACE, "width": 2}},
            name="Depot",
            customdata=np.stack([funnel_df["events"], funnel_df["status"]], axis=1),
            hovertemplate=(
                "%{text}: %{y:.2f} per 1k mi<br>%{customdata[0]} events over %{x:,.0f} mi"
                "<br>%{customdata[1]}<extra></extra>"
            ),
        )
    )
    fig.update_xaxes(title="Autonomous miles")
    fig.update_yaxes(title="Safety disengagements / 1k mi")
    return _layout(fig, "Depot funnel plot (safety disengagements)")


def odd_heatmap(odd: pd.DataFrame) -> go.Figure:
    order_w, order_t = ["clear", "rain", "fog"], ["day", "dusk", "night"]
    pv = odd.pivot(index="weather", columns="time_of_day", values="rate_per_1k_mi")
    ev = odd.pivot(index="weather", columns="time_of_day", values="events")
    mi = odd.pivot(index="weather", columns="time_of_day", values="autonomous_mi")
    pv, ev, mi = (t.loc[order_w, order_t] for t in (pv, ev, mi))
    scale = [[i / (len(SEQ_BLUE) - 1), c] for i, c in enumerate(SEQ_BLUE)]
    fig = go.Figure(
        go.Heatmap(
            z=pv.to_numpy(),
            x=order_t,
            y=order_w,
            colorscale=scale,
            xgap=2,
            ygap=2,
            customdata=np.stack([ev.to_numpy(), mi.to_numpy()], axis=-1),
            hovertemplate=(
                "%{y}, %{x}: %{z:.2f} per 1k mi<br>%{customdata[0]:.0f} events over "
                "%{customdata[1]:,.0f} mi<extra></extra>"
            ),
            colorbar={"title": "per 1k mi"},
        )
    )
    fig.update_yaxes(autorange="reversed")
    return _layout(fig, "Safety disengagement rate by operating domain")


def _table(df: pd.DataFrame) -> str:
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in row) + "</tr>"
        for row in df.itertuples(index=False)
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render(
    path: Path,
    kpis: list[tuple[str, str, str]],
    weekly: pd.DataFrame,
    comparison: pd.DataFrame,
    funnel_df: pd.DataFrame,
    odd: pd.DataFrame,
    watch: pd.DataFrame,
    checks: pd.DataFrame,
) -> Path:
    figs = [weekly_trend(weekly), release_forest(comparison), funnel(funnel_df), odd_heatmap(odd)]
    divs = [
        f.to_html(full_html=False, include_plotlyjs=False, config={"displaylogo": False})
        for f in figs
    ]
    tiles = "".join(
        f'<div class="tile"><div class="label">{html.escape(k)}</div>'
        f'<div class="value">{html.escape(v)}</div><div class="sub">{html.escape(s)}</div></div>'
        for k, v, s in kpis
    )
    watch_tbl = (
        watch.head(10)
        .assign(
            **{
                "28d miles": watch["autonomous_mi_28d"].map("{:,.0f}".format),
                "events": watch["interventions_28d"],
                "raw /1k mi": watch["raw_rate"].map("{:.2f}".format),
                "shrunk /1k mi": watch["posterior_mean"].map("{:.2f}".format),
                "P(rate > 1.5× fleet)": watch["p_exceeds"].map("{:.0%}".format),
            }
        )[
            [
                "vehicle_id",
                "depot_id",
                "28d miles",
                "events",
                "raw /1k mi",
                "shrunk /1k mi",
                "P(rate > 1.5× fleet)",
            ]
        ]
        .head(10)
    )
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fleet Operations Dashboard</title>
<script src="https://cdn.plot.ly/plotly-{get_plotlyjs_version()}.min.js"></script>
<style>
:root {{ --surface:{SURFACE}; --page:#f9f9f7; --ink:{INK}; --ink2:{INK_2}; --muted:{MUTED};
        --grid:{GRID}; }}
* {{ box-sizing: border-box; }}
body {{ margin:0; background:var(--page); color:var(--ink); font-family:{FONT}; }}
main {{ max-width:1200px; margin:0 auto; padding:24px 16px 48px; }}
h1 {{ font-size:22px; margin:0 0 4px; }}
p.lede {{ color:var(--ink2); margin:0 0 20px; max-width:80ch; }}
.tiles {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px;
          margin-bottom:16px; }}
.tile, .card {{ background:var(--surface); border:1px solid rgba(11,11,11,.10);
                border-radius:10px; }}
.tile {{ padding:14px 16px; }}
.label {{ color:var(--ink2); font-size:13px; }}
.value {{ font-size:26px; font-weight:600; margin:4px 0; font-variant-numeric:tabular-nums; }}
.sub {{ color:var(--muted); font-size:12px; }}
.card {{ padding:8px; margin-bottom:16px; overflow-x:auto; }}
.grid2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(420px,1fr)); gap:16px; }}
h2 {{ font-size:15px; margin:8px 8px 8px; }}
table {{ border-collapse:collapse; width:100%; font-size:13px; font-variant-numeric:tabular-nums; }}
th, td {{ text-align:left; padding:6px 8px; border-bottom:1px solid var(--grid); }}
th {{ color:var(--ink2); font-weight:600; }}
footer {{ color:var(--muted); font-size:12px; }}
@media (max-width: 520px) {{ .grid2 {{ grid-template-columns:1fr; }} }}
</style></head>
<body><main>
<h1>Autonomous fleet operations</h1>
<p class="lede">Simulated fleet, 26 weeks. Every rate carries an exact Poisson interval; release
comparisons are standardized to a common depot × hardware × weather × time-of-day mix.</p>
<div class="tiles">{tiles}</div>
<div class="card">{divs[0]}</div>
<div class="card">{divs[1]}</div>
<div class="grid2"><div class="card">{divs[2]}</div><div class="card">{divs[3]}</div></div>
<div class="grid2">
<div class="card"><h2>Vehicle watchlist (trailing 28 days, empirical-Bayes)</h2>
{_table(watch_tbl)}</div>
<div class="card"><h2>Data-quality checks</h2>{_table(checks)}</div>
</div>
<footer>Generated by <code>fleetmetrics</code>. Synthetic data; city names are labels only.</footer>
</main></body></html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    return path
