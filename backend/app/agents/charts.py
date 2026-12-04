import logging
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import matplotlib
import yaml
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.config import settings
from app.database.connection import get_engine

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
CHARTS_DIR = BACKEND_DIR / "static" / "charts"
RESPONSE_CONFIG_PATH = Path(__file__).resolve().parent / "response_config.yaml"

PALETTE = ["#2354b8", "#e87a30", "#2e8b6a", "#8e6bc6", "#0f1b2d", "#4b5563"]

ChartType = Literal["bar", "line", "pie", "histogram", "boxplot", "scatter"]


class ChartDecision(BaseModel):
    recommended: bool = Field(
        description="True solo si los datos ameritan una gráfica clara; False si es un único valor o no aporta visualización."
    )
    chart_type: ChartType | None = Field(
        default=None,
        description="Tipo de gráfico más adecuado entre los soportados.",
    )
    title: str = Field(
        default="", description="Título claro en español para la gráfica."
    )
    x_col: str | None = Field(
        default=None,
        description="Nombre exacto de la columna para el eje X / categorías.",
    )
    y_col: str | None = Field(
        default=None,
        description="Nombre exacto de la columna numérica para el eje Y / valores.",
    )
    x_label: str = Field(default="", description="Etiqueta legible del eje X.")
    y_label: str = Field(default="", description="Etiqueta legible del eje Y.")


@lru_cache(maxsize=1)
def load_response_config() -> dict[str, Any]:
    if not RESPONSE_CONFIG_PATH.exists():
        return {}
    return yaml.safe_load(RESPONSE_CONFIG_PATH.read_text(encoding="utf-8")) or {}


def _fetch_sql_data(sql_query: str) -> tuple[list[str], list[tuple[Any, ...]]]:
    cleaned = sql_query.strip().rstrip(";")
    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        return [], []

    engine = get_engine()
    with engine.connect() as conn:
        result = conn.execute(text(cleaned))
        columns = list(result.keys())
        rows = result.fetchmany(50)
    return columns, rows


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pick_default_columns(
    columns: list[str], rows: list[tuple[Any, ...]]
) -> tuple[str | None, str | None]:
    if not columns or not rows:
        return None, None
    numeric_cols: list[str] = []
    text_cols: list[str] = []
    for idx, col in enumerate(columns):
        sample = next((r[idx] for r in rows if r[idx] is not None), None)
        if _to_float(sample) is not None and not col.lower().endswith("_id"):
            numeric_cols.append(col)
        else:
            text_cols.append(col)

    if not numeric_cols:
        for idx, col in enumerate(columns):
            sample = next((r[idx] for r in rows if r[idx] is not None), None)
            if _to_float(sample) is not None:
                numeric_cols.append(col)

    x_col = text_cols[0] if text_cols else columns[0]
    y_col = numeric_cols[0] if numeric_cols else None
    return x_col, y_col


def _decide_chart(
    question: str,
    columns: list[str],
    rows: list[tuple[Any, ...]],
    supported_types: list[str],
) -> ChartDecision | None:
    from app.agents.sql_agent import _build_llm

    preview_rows = [dict(zip(columns, r)) for r in rows[:12]]
    prompt = (
        "Eres un especialista en visualización de datos.\n"
        f"Pregunta del usuario: {question}\n"
        f"Columnas disponibles: {columns}\n"
        f"Muestra de filas reales ({len(rows)} total): {preview_rows}\n"
        f"Tipos de gráfico soportados: {supported_types}\n\n"
        "Reglas:\n"
        "- Si hay menos de 2 filas (salvo distribución) o no hay columna numérica útil, "
        "marca recommended=False.\n"
        "- 'bar': comparaciones entre categorías o rankings.\n"
        "- 'line': evolución temporal (fechas, meses, años).\n"
        "- 'pie': participación/porcentaje con máximo 7 categorías.\n"
        "- 'scatter': relación entre 2 variables numéricas.\n"
        "- 'histogram' o 'boxplot': distribución estadística de una métrica numérica.\n"
        "- x_col y y_col DEBEN ser nombres exactos de la lista de columnas disponibles."
    )

    candidates = [
        (settings.llm_provider, settings.llm_model),
        (settings.llm_fallback_provider, settings.llm_fallback_model),
    ]
    for provider, model in candidates:
        if not provider or not model:
            continue
        llm = _build_llm(provider, model)
        if llm is None:
            continue
        try:
            structured = llm.with_structured_output(ChartDecision)
            decision = structured.invoke(prompt)
            if isinstance(decision, ChartDecision):
                return decision
        except Exception as exc:
            logger.warning(
                "Fallo al decidir gráfica con %s/%s: %s", provider, model, exc
            )

    return None


def _render_chart(
    decision: ChartDecision,
    columns: list[str],
    rows: list[tuple[Any, ...]],
) -> str | None:
    x_col = decision.x_col if decision.x_col in columns else None
    y_col = decision.y_col if decision.y_col in columns else None
    def_x, def_y = _pick_default_columns(columns, rows)
    x_col = x_col or def_x
    y_col = y_col or def_y

    if not y_col:
        return None

    y_idx = columns.index(y_col)
    x_idx = columns.index(x_col) if x_col and x_col in columns else 0

    chart_type = decision.chart_type or "bar"
    title = decision.title or f"{y_col} por {x_col}"

    fig, ax = plt.subplots(figsize=(9, 5), dpi=140)
    fig.patch.set_facecolor("#fcfbf8")
    ax.set_facecolor("#fcfbf8")

    try:
        if chart_type == "pie":
            labels = [str(r[x_idx]) for r in rows[:7]]
            values = [max(_to_float(r[y_idx]) or 0.0, 0.0) for r in rows[:7]]
            if sum(values) <= 0:
                plt.close(fig)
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

        elif chart_type == "line":
            xs = [str(r[x_idx]) for r in rows]
            ys = [_to_float(r[y_idx]) or 0.0 for r in rows]
            ax.plot(xs, ys, marker="o", linewidth=2.4, color=PALETTE[0])
            ax.fill_between(range(len(xs)), ys, color=PALETTE[0], alpha=0.08)
            ax.set_xlabel(decision.x_label or x_col or "")
            ax.set_ylabel(decision.y_label or y_col)
            plt.xticks(rotation=30, ha="right")
            ax.grid(axis="y", linestyle="--", alpha=0.4)

        elif chart_type == "scatter":
            xs = [_to_float(r[x_idx]) for r in rows]
            ys = [_to_float(r[y_idx]) for r in rows]
            pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None]
            if len(pairs) < 2:
                plt.close(fig)
                return None
            ax.scatter(
                [p[0] for p in pairs],
                [p[1] for p in pairs],
                color=PALETTE[1],
                alpha=0.8,
                s=55,
            )
            ax.set_xlabel(decision.x_label or x_col or "")
            ax.set_ylabel(decision.y_label or y_col)
            ax.grid(True, linestyle="--", alpha=0.4)

        elif chart_type == "histogram":
            vals = [
                _to_float(r[y_idx]) for r in rows if _to_float(r[y_idx]) is not None
            ]
            if len(vals) < 2:
                plt.close(fig)
                return None
            ax.hist(
                vals, bins=min(10, len(vals)), color=PALETTE[0], edgecolor="#fcfbf8"
            )
            ax.set_xlabel(decision.y_label or y_col)
            ax.set_ylabel("Frecuencia")
            ax.grid(axis="y", linestyle="--", alpha=0.4)

        elif chart_type == "boxplot":
            vals = [
                _to_float(r[y_idx]) for r in rows if _to_float(r[y_idx]) is not None
            ]
            if len(vals) < 2:
                plt.close(fig)
                return None
            ax.boxplot(
                vals,
                vert=True,
                patch_artist=True,
                boxprops={"facecolor": PALETTE[0], "alpha": 0.6},
            )
            ax.set_ylabel(decision.y_label or y_col)
            ax.grid(axis="y", linestyle="--", alpha=0.4)

        else:  # bar (default)
            labels = [str(r[x_idx])[:28] for r in rows[:15]]
            values = [_to_float(r[y_idx]) or 0.0 for r in rows[:15]]
            colors = [PALETTE[i % len(PALETTE)] for i in range(len(labels))]
            if len(labels) > 5 or any(len(lbl) > 14 for lbl in labels):
                ax.barh(labels[::-1], values[::-1], color=colors[::-1])
                ax.set_xlabel(decision.y_label or y_col)
                ax.grid(axis="x", linestyle="--", alpha=0.4)
            else:
                ax.bar(labels, values, color=colors)
                ax.set_ylabel(decision.y_label or y_col)
                plt.xticks(rotation=20, ha="right")
                ax.grid(axis="y", linestyle="--", alpha=0.4)

        ax.set_title(title, fontsize=12, fontweight="bold", color="#1c2230", pad=12)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        plt.tight_layout()

        CHARTS_DIR.mkdir(parents=True, exist_ok=True)
        filename = f"{uuid.uuid4().hex[:12]}.png"
        output_path = CHARTS_DIR / filename
        fig.savefig(output_path, facecolor=fig.get_facecolor())
        return f"/charts/{filename}"
    finally:
        plt.close(fig)


def generate_chart_for_query(question: str, sql_query: str | None) -> str | None:
    if not sql_query:
        return None

    config = load_response_config()
    viz_cfg = config.get("response", {}).get("visualization", {})
    if not viz_cfg.get("enabled", True):
        return None

    try:
        columns, rows = _fetch_sql_data(sql_query)
        if not columns or not rows:
            return None

        avoid_unnecessary = viz_cfg.get("avoid_unnecessary_charts", True)
        if avoid_unnecessary and len(rows) < 2:
            return None

        supported_types = viz_cfg.get(
            "supported_types",
            ["bar", "line", "pie", "histogram", "boxplot", "scatter"],
        )
        decision = _decide_chart(question, columns, rows, supported_types)
        if decision is None or not decision.recommended:
            return None

        return _render_chart(decision, columns, rows)
    except Exception as exc:
        logger.warning("No se pudo generar la gráfica automáticamente: %s", exc)
        return None
