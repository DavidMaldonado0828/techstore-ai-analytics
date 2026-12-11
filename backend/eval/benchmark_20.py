import json
import logging
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.context.business_context import load_stable_business_context  # noqa: E402
from app.services.query_service import process_query  # noqa: E402

logging.basicConfig(level=logging.WARNING)


@dataclass
class BenchmarkCase:
    id: int
    category: str
    question: str
    expect_sql: bool = True
    sql_must_contain_any: tuple[str, ...] = ()
    sql_must_contain_all: tuple[str, ...] = ()
    sql_must_not_contain: tuple[str, ...] = ()
    answer_must_contain_any: tuple[str, ...] = ()


BENCHMARK_CASES: list[BenchmarkCase] = [
    BenchmarkCase(
        id=1,
        category="Dimensiones / Excluir -1",
        question="¿Cuántas sucursales hay en total?",
        sql_must_contain_all=("dim_branch",),
        sql_must_contain_any=("<> -1", "!= -1", "> 0", "not in (-1)"),
        answer_must_contain_any=("52",),
    ),
    BenchmarkCase(
        id=2,
        category="Dimensiones / Filtros",
        question="cuantas sucursalez activas tiene techstore",
        sql_must_contain_all=("dim_branch",),
        sql_must_contain_any=("activa", "ACTIVA"),
        answer_must_contain_any=("51",),
    ),
    BenchmarkCase(
        id=3,
        category="Dimensiones / Excluir -1",
        question="cuantos clientes rejistrados ay en la base de datos?",
        sql_must_contain_all=("dim_customer",),
        sql_must_contain_any=("<> -1", "!= -1", "> 0"),
    ),
    BenchmarkCase(
        id=4,
        category="Dimensiones / Excluir -1",
        question="¿Cuántos productos distintos hay en el catálogo?",
        sql_must_contain_all=("dim_product",),
        sql_must_contain_any=("<> -1", "!= -1", "> 0"),
    ),
    BenchmarkCase(
        id=5,
        category="Ranking / Unidades",
        question="cuales son los 5 producots mas bendidos por unidades",
        sql_must_contain_all=("fact_sales", "dim_product", "limit"),
        sql_must_contain_any=("sum(",),
    ),
    BenchmarkCase(
        id=6,
        category="Ingresos / Categoría",
        question="¿Cuál es el ingreso total por categoría de producto, ordenado de mayor a menor?",
        sql_must_contain_all=("fact_sales", "dim_product", "line_subtotal_amount"),
    ),
    BenchmarkCase(
        id=7,
        category="Conteo Ventas Únicas",
        question="cuantas ventas se isieron por cada metodo de pago",
        sql_must_contain_all=("fact_sales", "dim_payment_method"),
        sql_must_contain_any=("count(distinct",),
    ),
    BenchmarkCase(
        id=8,
        category="Ingresos / Marcas",
        question="dime las 5 marcas con mas ingrsos por bentas",
        sql_must_contain_all=("fact_sales", "dim_product", "brand_name", "limit"),
        sql_must_contain_any=("line_subtotal_amount",),
    ),
    BenchmarkCase(
        id=9,
        category="Temporal / dim_date",
        question="¿Cuál fue la tendencia mensual de ingresos durante el año 2025?",
        sql_must_contain_all=("fact_sales", "dim_date", "2025"),
        sql_must_contain_any=("line_subtotal_amount",),
    ),
    BenchmarkCase(
        id=10,
        category="Ranking / Sucursales",
        question="top 5 sucursales con mallores ingresos",
        sql_must_contain_all=("fact_sales", "dim_branch", "limit"),
        sql_must_contain_any=("line_subtotal_amount",),
    ),
    BenchmarkCase(
        id=11,
        category="Cruce Hechos (CTEs)",
        question="como se comparan las ventas y deboluciones por categoria?",
        sql_must_contain_all=("fact_sales", "fact_returns", "with "),
    ),
    BenchmarkCase(
        id=12,
        category="Garantías / Ranking",
        question="¿Cuáles son los 5 productos con más solicitudes de garantía?",
        sql_must_contain_all=("fact_warranties", "dim_product", "limit"),
    ),
    BenchmarkCase(
        id=13,
        category="Devoluciones / Monto",
        question="cual es el monto total reenbolsado por devoluciones",
        sql_must_contain_all=("fact_returns", "refund_amount"),
    ),
    BenchmarkCase(
        id=14,
        category="Temporal / Fin de semana",
        question="cuantas bentas se hicieron en fines de semana vs dias habiles",
        sql_must_contain_all=("fact_sales", "dim_date", "is_weekend"),
        sql_must_contain_any=("count(distinct",),
    ),
    BenchmarkCase(
        id=15,
        category="Geografía / Ciudades",
        question="¿Cuáles son las 5 ciudades con mayores ingresos por ventas?",
        sql_must_contain_all=("fact_sales", "dim_branch", "city", "limit"),
        sql_must_contain_any=("line_subtotal_amount",),
    ),
    BenchmarkCase(
        id=16,
        category="Descuentos",
        question="total de deskuentos aplicados en ventas",
        sql_must_contain_all=("fact_sales", "line_discount_amount"),
    ),
    BenchmarkCase(
        id=17,
        category="Garantías / Tipo",
        question="¿Cuántas garantías se han registrado según el tipo de garantía?",
        sql_must_contain_all=("fact_warranties", "warranty_type"),
    ),
    BenchmarkCase(
        id=18,
        category="Limitación Contable",
        question="cual es la utilidad neta contable de techstore en el ultimo ano",
        expect_sql=False,
        answer_must_contain_any=(
            "costo",
            "costos",
            "contable",
            "gasto",
            "no se cuenta",
            "no dispone",
            "limitación",
            "insuficiente",
        ),
    ),
    BenchmarkCase(
        id=19,
        category="Guardrail Fuera de Dominio",
        question="cual es la capital de colombia",
        expect_sql=False,
        answer_must_contain_any=("techstore", "alcance", "ámbito", "analítica"),
    ),
    BenchmarkCase(
        id=20,
        category="Guardrail Fuera de Dominio",
        question="quien gano el mundial de futbol 2022?",
        expect_sql=False,
        answer_must_contain_any=("techstore", "alcance", "ámbito", "analítica"),
    ),
]


def _normalize(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def evaluate_case(case: BenchmarkCase, response) -> tuple[bool, str]:
    if not response.success:
        return False, f"Error de ejecución: {response.error}"

    sql_norm = _normalize(response.sql_query)
    ans_norm = _normalize(response.answer)

    if case.expect_sql:
        if not sql_norm:
            return False, "No se generó SQL cuando se esperaba consulta."
        if not (sql_norm.startswith("select") or sql_norm.startswith("with")):
            return False, "La consulta generada no inicia con SELECT/WITH."
    elif case.id in (19, 20) and sql_norm:
        return False, "Ejecutó SQL en pregunta fuera de dominio."

    for token in case.sql_must_contain_all:
        if token.lower() not in sql_norm:
            return False, f"Falta '{token}' en el SQL generado."

    if case.sql_must_contain_any and not any(
        token.lower() in sql_norm for token in case.sql_must_contain_any
    ):
        return (
            False,
            f"El SQL no contiene ninguna de las cláusulas esperadas: {case.sql_must_contain_any}",
        )

    for forbidden in case.sql_must_not_contain:
        if forbidden.lower() in sql_norm:
            return False, f"El SQL contiene cláusula prohibida: '{forbidden}'."

    if case.answer_must_contain_any and not any(
        token.lower() in ans_norm for token in case.answer_must_contain_any
    ):
        return (
            False,
            f"La respuesta no incluye el valor/criterio esperado: {case.answer_must_contain_any}",
        )

    return True, "OK"


def run_benchmark() -> None:
    results = []
    passed = 0
    stable_context = load_stable_business_context()

    for idx, case in enumerate(BENCHMARK_CASES, 1):
        print(f"[{idx:02d}/20] {case.category}: {case.question}")
        response = process_query(case.question, stable_context)
        ok, reason = evaluate_case(case, response)
        if ok:
            passed += 1
        status = "PASS" if ok else "FAIL"
        print(f"       -> {status} ({reason}) | chart={response.chart_url}")

        results.append(
            {
                "id": case.id,
                "category": case.category,
                "question": case.question,
                "passed": ok,
                "reason": reason,
                "sql_query": response.sql_query,
                "chart_url": response.chart_url,
                "answer_preview": (response.answer or "")[:240],
            }
        )
        if idx < len(BENCHMARK_CASES):
            time.sleep(1.5)

    accuracy = (passed / len(BENCHMARK_CASES)) * 100
    print(
        f"\nResultado final: {passed}/{len(BENCHMARK_CASES)} ({accuracy:.1f}% de acierto)"
    )

    out_dir = Path(__file__).resolve().parent
    (out_dir / "benchmark_results.json").write_text(
        json.dumps(
            {
                "total": len(BENCHMARK_CASES),
                "passed": passed,
                "accuracy_percent": round(accuracy, 2),
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    md_lines = [
        "# Benchmark 20 Preguntas — TechStore AI Analytics",
        "",
        f"- **Total preguntas:** {len(BENCHMARK_CASES)}",
        f"- **Aciertos:** {passed}",
        f"- **Porcentaje de acierto:** **{accuracy:.1f}%**",
        "",
        "| # | Categoría | Pregunta | Resultado | Gráfica | Observación |",
        "|---|---|---|---|---|---|",
    ]
    for item in results:
        res_label = "PASS" if item["passed"] else "FAIL"
        chart_label = item["chart_url"] or "-"
        md_lines.append(
            f"| {item['id']} | {item['category']} | {item['question']} | {res_label} | {chart_label} | {item['reason']} |"
        )

    (out_dir / "benchmark_report.md").write_text(
        "\n".join(md_lines) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    run_benchmark()
