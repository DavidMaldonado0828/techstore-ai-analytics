# Informe de evaluación técnica

**Proyecto:** TechStore AI Analytics  
**Fecha del informe:** 11 de diciembre de 2026  
**Versión de código de referencia:** commit `92ba101`

## 1. Objetivo

Documentar la evidencia disponible sobre las pruebas automatizadas, el benchmark de consultas de negocio y el comportamiento de selección de modelos. El informe distingue el resultado histórico guardado de la ejecución actual, que fue interrumpida y no produjo una evaluación completa.

## 2. Metodología y alcance

El benchmark está implementado en [`backend/eval/benchmark_20.py`](../backend/eval/benchmark_20.py). Define 20 preguntas sobre dimensiones, ventas, ingresos, devoluciones, garantías, limitaciones contables y preguntas fuera del dominio de TechStore. Para cada caso, `evaluate_case()` inspecciona la respuesta del servicio y aplica aserciones configuradas en el propio script.

Las comprobaciones incluyen, según el caso:

- Que haya o no SQL cuando se espera una consulta o una respuesta de rechazo.
- Que el SQL contenga nombres de tablas, columnas, cláusulas o patrones de texto esperados.
- Que en algunos casos la respuesta incluya un valor o término esperado.
- Que las preguntas fuera del dominio no ejecuten SQL.

El runner llama al servicio real `process_query()` y guarda artefactos JSON y Markdown al concluir todas las preguntas. No calcula una evaluación semántica independiente del SQL ni verifica exhaustivamente cada cifra contra una referencia de verdad. Por ello, el porcentaje que produce debe entenderse como **tasa de casos que satisfacen estas aserciones**, no como exactitud general del sistema.

También se ejecutó la suite unitaria local con `python -m unittest discover -s tests -v`: **75 pruebas pasaron**. Son pruebas de software (incluyen componentes simulados); no sustituyen la ejecución integrada contra Neon y los proveedores externos.

## 3. Configuración evaluada

La configuración del repositorio establece:

| Componente | Proveedor/modelo principal | Proveedor/modelo de respaldo o embeddings |
|---|---|---|
| Agente SQL | Groq — `openai/gpt-oss-120b` | Gemini — `gemini-3.5-flash-lite` |
| Response Analyzer | Groq — `openai/gpt-oss-120b` | Gemini — `gemini-3.5-flash-lite` |
| Embeddings RAG | — | Gemini — `gemini-embedding-001` |

Las variables se definen en `backend/app/core/config.py` y se muestran sin credenciales en [`backend/.env.example`](../backend/.env.example). La ejecución se inició con el entorno Python del proyecto, la configuración local de proveedores y la conexión externa. No se incluyen claves, contraseñas ni la URL de conexión en este informe.

El commit de referencia era `92ba101`. La versión efectiva de Python para la ejecución fue 3.14; el repositorio fija Python 3.12 en el Dockerfile del backend y en CI. No se pudo confirmar la equivalencia del entorno local con el entorno recomendado de contenedor.

## 4. Resultados disponibles

### Ejecución actual

La ejecución actual del benchmark quedó **incompleta y fue interrumpida**. No hay un resultado final válido de PASS/FAIL ni un porcentaje actual que pueda reportarse. La conexión externa estuvo activa y la primera pregunta recibió respuesta desde Groq, pero no se completó el ciclo de las 20 preguntas.

Durante el primer análisis de respuesta se observó un `BadRequestError` de Groq y el código intentó usar Gemini como fallback. La evidencia disponible no confirma aquí el resultado final de ese intento ni permite asignar una causa específica al error.

### Resultado histórico guardado

Los archivos [`backend/eval/benchmark_report.md`](../backend/eval/benchmark_report.md) y [`backend/eval/benchmark_results.json`](../backend/eval/benchmark_results.json) contienen un resultado anterior de **17 de 20 casos aprobados (85 % según las aserciones del benchmark)**. Este dato es histórico; no corresponde a la ejecución actual ni se presenta como rendimiento vigente.

En ese artefacto histórico fallaron:

| Caso | Pregunta resumida | Motivo registrado |
|---:|---|---|
| 3 | Conteo de clientes registrados | El SQL no contenía ninguna de las formas esperadas para excluir el identificador `-1`. |
| 8 | Cinco marcas con más ingresos | No se generó SQL cuando se esperaba una consulta. |
| 12 | Cinco productos con más solicitudes de garantía | No se generó SQL cuando se esperaba una consulta. |

Estos son los motivos que registra el artefacto histórico. No demuestran por sí solos que todos los demás resultados fueran semánticamente correctos.

## 5. Comportamiento observado del fallback

### Configuración frente a activación

Que Gemini esté configurado como respaldo no implica que se use en cada consulta. El código del Agente SQL construye agentes para los proveedores disponibles y utiliza `.with_fallbacks(...)` cuando puede construir más de uno. El Response Analyzer recorre la lista principal/respaldo y continúa con el siguiente proveedor si el principal no está disponible o falla.

En la ejecución actual sí se observó un intento de fallback en el **Response Analyzer**: el proveedor/modelo Groq registró `BadRequestError` y el código intentó Gemini. Esto constituye evidencia de fallback activado en ese componente para esa llamada. No hay evidencia suficiente para afirmar que Gemini completara correctamente el análisis.

La primera respuesta del Agente SQL se obtuvo desde Groq. En la ejecución observada no se confirmó una activación de fallback en el Agente SQL.

### Causa del error y calidad de los logs

El log del Response Analyzer registra proveedor, modelo y tipo de excepción (`BadRequestError`). El callback común también registra tipo de error y señala que podría intentarse fallback. Los logs disponibles no incluyen el detalle del cuerpo de respuesta del proveedor ni una causa más específica. Por tanto, **no se puede atribuir el error a autenticación, límite de solicitudes, disponibilidad, incompatibilidad del modelo, timeout u otra causa**.

El Response Analyzer deja más claro qué proveedor falló. En el Agente SQL, `.with_fallbacks(...)` no registra por sí mismo una línea explícita que confirme cuál proveedor tomó el relevo. El callback registra llamadas, modelos y errores, pero hace falta correlacionar eventos por petición para reconstruir la secuencia. Esta diferencia limita el diagnóstico de frecuencia y causa del fallback.

## 6. Limitaciones encontradas

- El benchmark actual no terminó; no se debe calcular ni inferir una métrica actual a partir de una ejecución parcial.
- El benchmark usa coincidencias de texto y SQL con criterios definidos caso por caso; no mide de manera exhaustiva la corrección del resultado, su relevancia o la calidad de la explicación.
- El resultado histórico de 85 % no tiene en esos artefactos suficiente contexto para tratarlo como repetible bajo la configuración actual.
- La ejecución observada muestra un error de proveedor por tipo, pero no aporta evidencia para identificar su causa raíz.
- La ejecución local usó Python 3.14, distinto de Python 3.12 indicado por Docker y CI.
- La suite unitaria pasó, pero las pruebas con mocks no prueban la disponibilidad en vivo de Neon, Groq, Gemini ni pgvector.

## 7. Conclusiones y posibles mejoras

La evidencia actual confirma que Groq respondió a la primera pregunta y que un `BadRequestError` de Groq activó un intento de fallback de Gemini en el Response Analyzer. No permite concluir que el fallback sea siempre exitoso ni establecer la causa raíz del error. Tampoco demuestra fallback activado en el Agente SQL durante esta ejecución.

Para una evaluación futura y reproducible se recomienda:

1. Volver a ejecutar el benchmark completo en un entorno controlado con la versión Python esperada y guardar fecha, commit, configuración no secreta, proveedores usados y estado final por caso.
2. Mejorar el registro de fallback para que cada intento indique componente, proveedor/modelo, proveedor/modelo de destino y clase de error, manteniendo secretos y datos sensibles fuera de los logs.
3. Hacer que los resultados por caso incluyan métricas y proveedores observados, además del SQL y el motivo PASS/FAIL, o añadir un artefacto de trazabilidad separado.
4. Fortalecer las aserciones con resultados esperados verificables y revisión humana de una muestra; conservar por separado las pruebas estructurales de SQL y la evaluación de calidad de respuesta.
5. Investigar el `BadRequestError` con detalles seguros del proveedor antes de modificar modelos o parámetros. La evidencia disponible no justifica todavía un cambio específico de configuración.

No se modificó código ni configuración como parte de esta evaluación. Este documento es el único archivo creado o actualizado para el reporte.
