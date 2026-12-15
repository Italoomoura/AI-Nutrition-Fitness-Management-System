"""The weight chart of the Goal page (T43): the weight history, the target weight and the forecasts as dashed lines.

Pure functions that build a Plotly figure from plain numbers (no database, no Streamlit), so they are easy to test.
A forecast line is an estimate and is drawn dashed: a straight line from the current weight to the target weight at the date given by
the formula of T35 (constant intake, so a constant change), or the steps of the model of T37 (one point every 4 weeks).
"""
from datetime import timedelta

import plotly.graph_objects as go

NAVY, TEAL, BLUE, ORANGE, MUTED = "#142C46", "#008C95", "#367BC3", "#E58A32", "#64748B"
GRID = "#E5EBF0"


def straight_forecast(today, current_kg, target_kg, weeks):
    """[(date, kg), (date, kg)]: from the current weight today to the target weight after `weeks` weeks. Empty without a result
    (weeks None) or when the target is already reached (weeks 0)."""
    if not weeks or weeks <= 0:
        return []
    return [(today, float(current_kg)), (today + timedelta(days=round(float(weeks) * 7)), float(target_kg))]


def model_forecast_points(today, current_kg, trajectory):
    """[(date, kg), ...] from the current weight and the (weeks, weight) steps of forecast.ForecastResult.trajectory."""
    if not trajectory:
        return []
    return [(today, float(current_kg))] + [(today + timedelta(days=round(float(w) * 7)), float(kg)) for w, kg in trajectory]


def weight_figure(weights, target_kg=None, forecasts=(), height=470):
    """weights: [(date, kg)] oldest first. target_kg: the target weight (a horizontal line over the whole chart) or None.
    forecasts: [(name, [(date, kg), ...], colour)], drawn dashed. Returns a plotly Figure."""
    fig = go.Figure()
    if weights:
        fig.add_trace(go.Scatter(x=[d for d, _ in weights], y=[kg for _, kg in weights], name="Weight", mode="lines+markers",
                                 line=dict(color=TEAL, width=2), marker=dict(size=4),
                                 hovertemplate="%{x|%d %b %Y}: %{y:.1f} kg<extra></extra>"))
    dates = [d for d, _ in weights] + [d for _, points in [(n, p) for n, p, _ in forecasts] for d, _ in points]
    if target_kg is not None and dates:
        fig.add_trace(go.Scatter(x=[min(dates), max(dates)], y=[float(target_kg)] * 2, name="Target weight", mode="lines",
                                 line=dict(color=ORANGE, width=2), hovertemplate="Target: %{y:.1f} kg<extra></extra>"))
    for name, points, colour in forecasts:
        if points:
            fig.add_trace(go.Scatter(x=[d for d, _ in points], y=[kg for _, kg in points], name=name, mode="lines+markers",
                                     line=dict(color=colour, width=2, dash="dash"), marker=dict(size=6),
                                     hovertemplate="%{x|%d %b %Y}: %{y:.1f} kg<extra></extra>"))
    fig.update_layout(template="plotly_white", paper_bgcolor="#FFFFFF", plot_bgcolor="#FFFFFF", height=height,
                      font=dict(color=NAVY, size=13), margin=dict(l=20, r=30, t=50, b=40), hovermode="x unified",
                      title=dict(text="Weight history, target and forecast (estimates)", font=dict(size=17)),
                      legend=dict(orientation="h", yanchor="top", y=-0.12, xanchor="left", x=0))
    fig.update_xaxes(gridcolor=GRID, automargin=True)
    fig.update_yaxes(title_text="Weight (kg)", gridcolor=GRID, automargin=True)
    return fig
