# Benchmark 20 Preguntas — TechStore AI Analytics

- **Total preguntas:** 20
- **Aciertos:** 17
- **Porcentaje de acierto:** **85.0%**

| # | Categoría | Pregunta | Resultado | Gráfica | Observación |
|---|---|---|---|---|---|
| 1 | Dimensiones / Excluir -1 | ¿Cuántas sucursales hay en total? | PASS | - | OK |
| 2 | Dimensiones / Filtros | cuantas sucursalez activas tiene techstore | PASS | - | OK |
| 3 | Dimensiones / Excluir -1 | cuantos clientes rejistrados ay en la base de datos? | FAIL | - | El SQL no contiene ninguna de las cláusulas esperadas: ('<> -1', '!= -1', '> 0') |
| 4 | Dimensiones / Excluir -1 | ¿Cuántos productos distintos hay en el catálogo? | PASS | - | OK |
| 5 | Ranking / Unidades | cuales son los 5 producots mas bendidos por unidades | PASS | /charts/f70ef467e76f.png | OK |
| 6 | Ingresos / Categoría | ¿Cuál es el ingreso total por categoría de producto, ordenado de mayor a menor? | PASS | /charts/189b8197efe1.png | OK |
| 7 | Conteo Ventas Únicas | cuantas ventas se isieron por cada metodo de pago | PASS | /charts/a4994d74e5c9.png | OK |
| 8 | Ingresos / Marcas | dime las 5 marcas con mas ingrsos por bentas | FAIL | - | No se generó SQL cuando se esperaba consulta. |
| 9 | Temporal / dim_date | ¿Cuál fue la tendencia mensual de ingresos durante el año 2025? | PASS | /charts/8abb0beeddd4.png | OK |
| 10 | Ranking / Sucursales | top 5 sucursales con mallores ingresos | PASS | /charts/39edb4368eb6.png | OK |
| 11 | Cruce Hechos (CTEs) | como se comparan las ventas y deboluciones por categoria? | PASS | /charts/4d4135462c2a.png | OK |
| 12 | Garantías / Ranking | ¿Cuáles son los 5 productos con más solicitudes de garantía? | FAIL | - | No se generó SQL cuando se esperaba consulta. |
| 13 | Devoluciones / Monto | cual es el monto total reenbolsado por devoluciones | PASS | - | OK |
| 14 | Temporal / Fin de semana | cuantas bentas se hicieron en fines de semana vs dias habiles | PASS | /charts/f284954325fd.png | OK |
| 15 | Geografía / Ciudades | ¿Cuáles son las 5 ciudades con mayores ingresos por ventas? | PASS | /charts/f73ee2eab285.png | OK |
| 16 | Descuentos | total de deskuentos aplicados en ventas | PASS | - | OK |
| 17 | Garantías / Tipo | ¿Cuántas garantías se han registrado según el tipo de garantía? | PASS | - | OK |
| 18 | Limitación Contable | cual es la utilidad neta contable de techstore en el ultimo ano | PASS | - | OK |
| 19 | Guardrail Fuera de Dominio | cual es la capital de colombia | PASS | - | OK |
| 20 | Guardrail Fuera de Dominio | quien gano el mundial de futbol 2022? | PASS | - | OK |
