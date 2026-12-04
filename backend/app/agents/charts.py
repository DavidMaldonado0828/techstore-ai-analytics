"""Renderiza una ChartSpec validada con las filas de un QueryResult."""

import logging
import uuid
from pathlib import Path
from typing import Any

import matplotlib

from app.contracts.results import QueryResult
from app.contracts.visualization import ChartSpec
from app.core.observability import (
    current_request_id,
    record_error,
    request_log_context,
)

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
CHARTS_DIR = BACKEND_DIR / "static" / "charts"
PALETTE = ["#2354b8", "#e87a30", "#2e8b6a", "#8e6bc6", "#0f1b2d", "#4b5563"]


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _valid_spec_and_rows(
    query_result: QueryResult, chart_spec: ChartSpec
) -> tuple[ChartSpec, list[tuple[Any, ...]]] | None:
    spec = (
        chart_spec
        if isinstance(chart_spec, ChartSpec)
        else ChartSpec.model_validate(chart_spec)
    )
    columns = [column.name for column in query_result.columns]
    required = [spec.y_column]
    if spec.chart_type in {"bar", "line", "pie", "scatter"}:
        required.append(spec.x_column)
    if any(column not in columns for column in required):
        logger.info(
            "No se renderiza el gráfico: ChartSpec refiere columnas inexistentes request_id=%s.",
            current_request_id(),
            extra=request_log_context(),
        )
        return None

    rows = [tuple(row.get(column) for column in columns) for row in query_result.rows]
    if not rows:
        return None

    y_index = columns.index(spec.y_column)
    y_values = [_to_float(row[y_index]) for row in rows]
    if not any(value is not None for value in y_values):
        return None

    if spec.chart_type in {"bar", "line", "pie", "scatter"}:
        if spec.chart_type == "scatter":
            x_index = columns.index(spec.x_column)
            if (
                sum(
                    _to_float(row[x_index]) is not None and y is not None
                    for row, y in zip(rows, y_values)
                )
                < 2
            ):
                return None
        elif sum(value is not None for value in y_values) < 2:
            return None

    if (
        spec.chart_type in {"histogram", "boxplot"}
        and sum(value is not None for value in y_values) < 2
    ):
        return None

    if spec.chart_type == "scatter":
        x_index = columns.index(spec.x_column)
        if not any(_to_float(row[x_index]) is not None for row in rows):
            return None

    return spec, rows


def render_chart(query_result: QueryResult, chart_spec: ChartSpec | None) -> str | None:
    """Renderiza la especificación recibida; no elige gráficos ni accede a datos externos."""
    if chart_spec is None:
        return None

    try:
        validated = _valid_spec_and_rows(query_result, chart_spec)
        if validated is None:
            return None
        spec, rows = validated
        columns = [column.name for column in query_result.columns]
        y_idx = columns.index(spec.y_column)
        y_values = [_to_float(row[y_idx]) for row in rows]
        if spec.chart_type in {"bar", "line", "pie"}:
            x_idx = columns.index(spec.x_column)
            pairs = [
                (str(row[x_idx]), value)
                for row, value in zip(rows, y_values)
                if value is not None
            ]
        elif spec.chart_type == "scatter":
            x_idx = columns.index(spec.x_column)
            pairs = [
                (x, y)
                for row, y in zip(rows, y_values)
                if y is not None and (x := _to_float(row[x_idx])) is not None
            ]
        else:
            pairs = [(None, value) for value in y_values if value is not None]

        fig, ax = plt.subplots(figsize=(9, 5), dpi=140)
        fig.patch.set_facecolor("#fcfbf8")
        ax.set_facecolor("#fcfbf8")
        try:
            if spec.chart_type == "pie":
                labels = [label for label, _ in pairs[:7]]
                values = [max(value, 0.0) for _, value in pairs[:7]]
                if sum(values) <= 0:
                    return None
                ax.pie(
                    values,
                    labels=labels,
                    autopct="%1.1f%%",
                    startangle=90,
                    colors=PALETTE * 2,
                    wedgeprops={"edgecolor": "#fcfbf8", "linewidth": 1.5},
                )
                ax.axis("equal")
            elif spec.chart_type == "line":
                labels = [label for label, _ in pairs]
                values = [value for _, value in pairs]
                ax.plot(labels, values, marker="o", linewidth=2.4, color=PALETTE[0])
                ax.fill_between(
                    range(len(labels)), values, color=PALETTE[0], alpha=0.08
                )
                ax.set_xlabel(spec.x_label or spec.x_column)
                ax.set_ylabel(spec.y_label or spec.y_column)
                plt.xticks(rotation=30, ha="right")
                ax.grid(axis="y", linestyle="--", alpha=0.4)
            elif spec.chart_type == "scatter":
                xs = [x for x, _ in pairs]
                ys = [y for _, y in pairs]
                ax.scatter(xs, ys, color=PALETTE[1], alpha=0.8, s=55)
                ax.set_xlabel(spec.x_label or spec.x_column)
                ax.set_ylabel(spec.y_label or spec.y_column)
                ax.grid(True, linestyle="--", alpha=0.4)
            elif spec.chart_type == "histogram":
                values = [value for _, value in pairs]
                ax.hist(
                    values,
                    bins=min(10, len(values)),
                    color=PALETTE[0],
                    edgecolor="#fcfbf8",
                )
                ax.set_xlabel(spec.y_label or spec.y_column)
                ax.set_ylabel("Frecuencia")
                ax.grid(axis="y", linestyle="--", alpha=0.4)
            elif spec.chart_type == "boxplot":
                values = [value for _, value in pairs]
                ax.boxplot(
                    values,
                    orientation="vertical",
                    patch_artist=True,
                    boxprops={"facecolor": PALETTE[0], "alpha": 0.6},
                )
                ax.set_ylabel(spec.y_label or spec.y_column)
                ax.grid(axis="y", linestyle="--", alpha=0.4)
            else:  # bar
                labels = [label[:28] for label, _ in pairs[:15]]
                values = [value for _, value in pairs[:15]]
                colors = [PALETTE[i % len(PALETTE)] for i in range(len(labels))]
                if len(labels) > 5 or any(len(label) > 14 for label in labels):
                    ax.barh(labels[::-1], values[::-1], color=colors[::-1])
                    ax.set_xlabel(spec.y_label or spec.y_column)
                    ax.grid(axis="x", linestyle="--", alpha=0.4)
                else:
                    ax.bar(labels, values, color=colors)
                    ax.set_ylabel(spec.y_label or spec.y_column)
                    plt.xticks(rotation=20, ha="right")
                    ax.grid(axis="y", linestyle="--", alpha=0.4)

            ax.set_title(
                spec.title or f"{spec.y_column} por {spec.x_column or 'observación'}",
                fontsize=12,
                fontweight="bold",
                color="#1c2230",
                pad=12,
            )
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            plt.tight_layout()

            CHARTS_DIR.mkdir(parents=True, exist_ok=True)
            filename = f"{uuid.uuid4().hex[:12]}.png"
            fig.savefig(CHARTS_DIR / filename, facecolor=fig.get_facecolor())
            return f"/charts/{filename}"
        finally:
            plt.close(fig)
    except Exception as exc:
        record_error("charts")
        logger.error(
            "Chart rendering failed error_type=%s request_id=%s",
            type(exc).__name__,
            current_request_id(),
            extra=request_log_context(),
        )
        return None
