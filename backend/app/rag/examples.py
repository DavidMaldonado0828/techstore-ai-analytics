"""Ejemplos curados Pregunta -> SQL para indexar en el RAG (Few-Shot)."""

SQL_EXAMPLES: list[dict[str, str]] = [
    {
        "topic": "sucursales_y_miembro_desconocido",
        "question": "¿Cuántas sucursales hay en total o por estado?",
        "sql": (
            "SELECT status, COUNT(*) AS total_branches\n"
            "FROM dim_branch\n"
            "WHERE branch_id <> -1\n"
            "GROUP BY status\n"
            "ORDER BY total_branches DESC;"
        ),
        "rule": (
            "Excluir siempre el miembro desconocido (branch_id <> -1) al contar "
            "sucursales, productos o clientes reales."
        ),
    },
    {
        "topic": "conteo_ventas_unicas",
        "question": "¿Cuántas ventas se realizaron por método de pago en el último año?",
        "sql": (
            "SELECT pm.payment_method_name,\n"
            "       COUNT(DISTINCT fs.sale_id) AS total_sales\n"
            "FROM fact_sales fs\n"
            "JOIN dim_payment_method pm ON fs.payment_method_id = pm.payment_method_id\n"
            "JOIN dim_date d ON fs.date_sk = d.date_sk\n"
            "WHERE fs.payment_method_id <> -1\n"
            "  AND d.year = (SELECT MAX(year) FROM dim_date)\n"
            "GROUP BY pm.payment_method_name\n"
            "ORDER BY total_sales DESC;"
        ),
        "rule": (
            "fact_sales tiene granularidad de línea de detalle. Usar SIEMPRE "
            "COUNT(DISTINCT sale_id) para contar ventas, nunca COUNT(*)."
        ),
    },
    {
        "topic": "top_productos_unidades",
        "question": "¿Cuáles son los 5 productos más vendidos por cantidad de unidades?",
        "sql": (
            "SELECT p.product_id,\n"
            "       p.product_name,\n"
            "       SUM(fs.quantity) AS total_units\n"
            "FROM fact_sales fs\n"
            "JOIN dim_product p ON fs.product_id = p.product_id\n"
            "WHERE fs.product_id <> -1\n"
            "GROUP BY p.product_id, p.product_name\n"
            "ORDER BY total_units DESC\n"
            "LIMIT 5;"
        ),
        "rule": (
            "Para unidades vendidas usar SUM(quantity). Excluir product_id <> -1 y "
            "agregar LIMIT en rankings."
        ),
    },
    {
        "topic": "ingresos_por_categoria_y_marca",
        "question": "¿Cuál es el ingreso total por categoría de producto y marca?",
        "sql": (
            "SELECT p.category,\n"
            "       p.brand_name,\n"
            "       SUM(fs.line_subtotal_amount) AS total_revenue\n"
            "FROM fact_sales fs\n"
            "JOIN dim_product p ON fs.product_id = p.product_id\n"
            "WHERE fs.product_id <> -1\n"
            "GROUP BY p.category, p.brand_name\n"
            "ORDER BY total_revenue DESC;"
        ),
        "rule": (
            "Para ingresos usar SUM(line_subtotal_amount). Las marcas están dentro "
            "de dim_product (no existe dim_brand)."
        ),
    },
    {
        "topic": "comparacion_hechos_con_cte",
        "question": "¿Cómo se comparan las ventas y devoluciones por categoría?",
        "sql": (
            "WITH sales_by_cat AS (\n"
            "    SELECT p.category,\n"
            "           COUNT(DISTINCT fs.sale_id) AS total_sales,\n"
            "           SUM(fs.line_subtotal_amount) AS total_revenue\n"
            "    FROM fact_sales fs\n"
            "    JOIN dim_product p ON fs.product_id = p.product_id\n"
            "    WHERE fs.product_id <> -1\n"
            "    GROUP BY p.category\n"
            "),\n"
            "returns_by_cat AS (\n"
            "    SELECT p.category,\n"
            "           COUNT(DISTINCT fr.after_sales_id) AS total_returns,\n"
            "           SUM(fr.refund_amount) AS total_refunds\n"
            "    FROM fact_returns fr\n"
            "    JOIN dim_product p ON fr.product_id = p.product_id\n"
            "    WHERE fr.product_id <> -1\n"
            "    GROUP BY p.category\n"
            ")\n"
            "SELECT s.category,\n"
            "       s.total_sales,\n"
            "       s.total_revenue,\n"
            "       COALESCE(r.total_returns, 0) AS total_returns,\n"
            "       COALESCE(r.total_refunds, 0) AS total_refunds\n"
            "FROM sales_by_cat s\n"
            "LEFT JOIN returns_by_cat r ON s.category = r.category\n"
            "ORDER BY s.total_revenue DESC;"
        ),
        "rule": (
            "NUNCA hacer JOIN directo entre fact_sales, fact_returns o fact_warranties. "
            "Calcular cada hecho en CTEs (WITH) independientes y luego unir por dimensión."
        ),
    },
    {
        "topic": "garantias_por_producto",
        "question": "¿Cuáles son los productos con más solicitudes de garantía?",
        "sql": (
            "SELECT p.product_name,\n"
            "       p.brand_name,\n"
            "       COUNT(DISTINCT fw.after_sales_id) AS total_warranties\n"
            "FROM fact_warranties fw\n"
            "JOIN dim_product p ON fw.product_id = p.product_id\n"
            "WHERE fw.product_id <> -1\n"
            "GROUP BY p.product_name, p.brand_name\n"
            "ORDER BY total_warranties DESC\n"
            "LIMIT 10;"
        ),
        "rule": (
            "Para garantías usar fact_warranties y contar after_sales_id distintos. "
            "Excluir product_id <> -1."
        ),
    },
    {
        "topic": "tendencia_mensual_fechas",
        "question": "¿Cuál fue la tendencia mensual de ingresos en un año?",
        "sql": (
            "SELECT d.year,\n"
            "       d.month,\n"
            "       d.month_name,\n"
            "       SUM(fs.line_subtotal_amount) AS monthly_revenue\n"
            "FROM fact_sales fs\n"
            "JOIN dim_date d ON fs.date_sk = d.date_sk\n"
            "WHERE d.year = 2025\n"
            "GROUP BY d.year, d.month, d.month_name\n"
            "ORDER BY d.year, d.month;"
        ),
        "rule": (
            "La clave date_sk tiene formato entero YYYYMMDD. Unir con dim_date para "
            "agrupar por year, month o quarter."
        ),
    },
]
