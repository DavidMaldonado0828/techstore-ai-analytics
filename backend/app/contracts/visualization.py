from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ChartType = Literal["bar", "line", "pie", "histogram", "boxplot", "scatter"]


class ChartSpec(BaseModel):
    """Instrucciones de visualización; no genera gráficos ni consulta datos."""

    model_config = ConfigDict(populate_by_name=True)

    chart_type: ChartType = Field(description="Tipo de gráfico entre los soportados.")
    x_column: str | None = Field(
        default=None,
        alias="x_col",
        description="Nombre exacto de la columna para el eje X o categorías.",
    )
    y_column: str | None = Field(
        default=None,
        alias="y_col",
        description="Nombre exacto de la columna numérica para el eje Y.",
    )
    title: str = Field(default="", description="Título claro en español.")
    x_label: str = Field(default="", description="Etiqueta legible del eje X.")
    y_label: str = Field(default="", description="Etiqueta legible del eje Y.")

    @model_validator(mode="after")
    def validate_columns_for_type(self):
        if self.chart_type in {"bar", "line", "pie", "scatter"}:
            if not self.x_column or not self.y_column:
                raise ValueError(
                    f"{self.chart_type} requiere x_column y y_column"
                )
        elif self.chart_type in {"histogram", "boxplot"} and not self.y_column:
            raise ValueError(f"{self.chart_type} requiere y_column")
        return self

    @property
    def x_col(self) -> str | None:
        """Nombre anterior que conserva la compatibilidad con el renderizador y el esquema del LLM."""
        return self.x_column

    @property
    def y_col(self) -> str | None:
        """Nombre anterior que conserva la compatibilidad con el renderizador y el esquema del LLM."""
        return self.y_column


class ChartDecision(ChartSpec):
    """Estructura de decisión actual del LLM, compatible con ChartSpec."""

    recommended: bool = Field(
        description="True si los datos ameritan una gráfica clara."
    )
    chart_type: ChartType | None = Field(
        default=None, description="Tipo de gráfico más adecuado entre los soportados."
    )

    @model_validator(mode="after")
    def validate_columns_for_type(self):
        # El renderizador actual elige columnas predeterminadas si el LLM las omite.
        return self
