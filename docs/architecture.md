# Arquitectura de TechStore AI Analytics

Este documento describe cómo se relacionan el frontend, la API, los componentes de IA y PostgreSQL, y qué ocurre desde que una persona envía una pregunta hasta que recibe una respuesta. La arquitectura se resume en el diagrama y se desarrolla en las secciones siguientes.

![Arquitectura de TechStore AI Analytics](arquitectura.svg)

## 1. Vista general

El sistema se organiza en cuatro partes:

1. **Presentación:** aplicación React servida con Vite durante el desarrollo y con Nginx en el contenedor del frontend.
2. **API y orquestación:** FastAPI valida solicitudes y enruta las consultas al servicio de aplicación. El servicio coordina recuperación RAG, agente SQL, análisis del resultado y renderizado de gráficas.
3. **Datos:** Neon PostgreSQL aloja el modelo analítico Gold y las tablas de `pgvector` usadas por la recuperación semántica.
4. **Modelos externos:** Groq y Gemini generan texto; Gemini también genera embeddings para RAG.

El frontend se comunica con la API mediante HTTP. El backend se conecta a Neon y, según la configuración y disponibilidad, a los proveedores de IA. La aplicación no se conecta directamente a la base de datos desde el navegador.

## 2. Componentes y responsabilidades

### 2.1 Frontend

La aplicación está en `frontend/` y usa React y Vite. El cliente API envía preguntas a `POST /api/v1/queries` y consulta `GET /api/v1/health`. La interfaz puede presentar la respuesta, datos tabulares y gráficas. El endpoint base se puede cambiar con `VITE_API_URL`; en desarrollo el código usa `http://127.0.0.1:8000/api/v1` por defecto.

En el despliegue Compose, Nginx sirve los recursos estáticos y hace proxy de las rutas `/api/` hacia el servicio backend. En desarrollo, Vite y Uvicorn son procesos separados.

### 2.2 API y servicio de consulta

`backend/app/main.py` crea la aplicación FastAPI, carga al iniciar el contexto estable del negocio, agrega middleware de observabilidad e incluye las rutas bajo `/api/v1`. La ruta de consultas valida el contrato `QueryRequest` y llama a `process_query()` en `backend/app/services/query_service.py`.

La solicitud debe incluir `question` con una longitud de 3 a 1000 caracteres. La respuesta usa el contrato `QueryResponse`, con campos como pregunta, respuesta, SQL, pasos del agente, estado, errores, gráfico, datos tabulares y métricas. Algunos campos son opcionales porque dependen de las etapas que se completen.

### 2.3 Contexto de negocio: CAG y RAG

El contexto llega al agente por dos caminos distintos:

- **CAG estable:** `backend/app/context/business_context.py` lee `docs/business_rules.md`, comprueba que existan secciones de reglas requeridas y construye un contexto compacto. Ese contenido se carga al inicio de la aplicación y se reutiliza en las consultas. Si faltan secciones obligatorias o el documento no está disponible, la carga del contexto falla explícitamente.
- **RAG recuperado:** `backend/app/rag/retriever.py` convierte la pregunta en una búsqueda de similitud y recupera hasta `RAG_TOP_K` fragmentos de la colección `RAG_COLLECTION_NAME` en `pgvector`. Utiliza `GoogleGenerativeAIEmbeddings`, con `EMBEDDING_MODEL` y `GEMINI_API_KEY`.

La ingesta se realiza bajo demanda mediante `backend/app/rag/ingest.py`, no como parte de cada petición. El código indexa `docs/database_schema.md`, `docs/glossary.md` y los ejemplos definidos en `backend/app/rag/examples.py`. No indexa automáticamente todos los archivos de `docs/`. La ingesta requiere una URL de base con permisos de escritura y una clave Gemini; usa `DATABASE_ADMIN_URL` si está definida y, si no, intenta `DATABASE_URL`. La colección se reemplaza durante la ingesta (`pre_delete_collection=True`).

En runtime, si no están configurados `DATABASE_URL` o `GEMINI_API_KEY`, o si falla la recuperación, el retriever devuelve contexto RAG vacío y el flujo continúa. Esto no elimina el CAG estable, que se carga por separado.

### 2.4 Agente SQL

`backend/app/agents/sql_agent.py` construye un agente LangChain de tipo tool-calling. Recibe la pregunta, el contexto CAG y los fragmentos RAG. Puede inspeccionar las tablas autorizadas y sus esquemas; su herramienta de ejecución SQL se reemplaza por una implementación controlada del proyecto.

La configuración de chat está centralizada en `backend/app/agents/llm.py` y `backend/app/core/config.py`:

| Prioridad | Proveedor | Modelo configurado | Propósito |
|---|---|---|---|
| Principal | Groq | `openai/gpt-oss-120b` | Generación del Agente SQL |
| Respaldo | Gemini | `gemini-3.5-flash-lite` | Se intenta si está configurado y el agente principal falla |

El código crea los clientes disponibles según sus credenciales. Si están disponibles dos agentes, combina el primero con `.with_fallbacks(...)`; si solo se construye uno, no hay un segundo agente que utilizar como respaldo.

### 2.5 Validación y ejecución SQL

`backend/app/database/sql_executor.py` valida el SQL propuesto antes de conectarse a la base. Entre los controles comprobables están:

- Aceptar una sola consulta de lectura; el parser se configura para PostgreSQL.
- Restringir referencias físicas a las ocho tablas listadas en `backend/app/database/tables.py`, dentro del esquema `gold` o sin esquema explícito.
- Rechazar operaciones de escritura, sentencias múltiples, bloqueos, funciones con efectos secundarios y funciones no reconocidas.
- Ejecutar con `SET TRANSACTION READ ONLY`, `statement_timeout` y `search_path` local configurado como `pg_catalog, gold`.
- Verificar que la conexión use el rol PostgreSQL `techstore_agent`.
- Recuperar como máximo `SQL_MAX_ROWS` filas más una para detectar y señalar truncamiento.

El rol configurado en PostgreSQL debe tener permisos apropiados. La validación del código es una defensa adicional y no sustituye el control de acceso de la base de datos. Los límites de intentos SQL rechazados y de ejecución del agente se controlan por configuración.

### 2.6 Response Analyzer y gráficos

Después de una ejecución SQL exitosa, `backend/app/services/query_service.py` entrega el `QueryResult` al Response Analyzer. Este recibe la pregunta original, contexto CAG/RAG y las columnas y filas ya obtenidas. No ejecuta una consulta nueva a la base para analizar el resultado.

| Prioridad | Proveedor | Modelo configurado | Propósito |
|---|---|---|---|
| Principal | Groq | `openai/gpt-oss-120b` | Interpretación del resultado |
| Respaldo | Gemini | `gemini-3.5-flash-lite` | Segundo intento si el proveedor anterior falla |

El Analyzer utiliza salida estructurada validada por Pydantic y puede producir una `ChartSpec` opcional. El código valida que las columnas requeridas existan y que los datos sean utilizables. `backend/app/agents/charts.py` dibuja la especificación recibida; el renderizado no vuelve a consultar Neon. Si el análisis o la gráfica fallan, el servicio conserva la respuesta del agente cuando es posible y registra el error correspondiente.

El Analyzer recibe como máximo `RESPONSE_ANALYZER_MAX_ROWS` filas. El sistema agrega limitaciones a la respuesta cuando el resultado SQL fue truncado o cuando el Analyzer recibe solo una parte de las filas disponibles.

### 2.7 Base de datos

Neon PostgreSQL aloja dos usos lógicos:

- **Modelo analítico Gold**, consultado por el agente:
  - Hechos: `fact_sales`, `fact_returns`, `fact_warranties`.
  - Dimensiones: `dim_product`, `dim_branch`, `dim_customer`, `dim_date`, `dim_payment_method`.
- **Almacenamiento vectorial**, usado por LangChain PGVector para la colección RAG y sus embeddings. No es una tabla Gold adicional desde la perspectiva del agente.

La conexión SQLAlchemy configura `DB_SCHEMA` (por defecto `gold`) y muestra al toolkit solo la lista `GOLD_TABLES`. El ejecutor también comprueba el rol y establece su propio `search_path` local de consulta.

### 2.8 Modelos de IA: dos funciones de Gemini

Groq es el proveedor principal de chat en los valores configurados por defecto. Gemini tiene dos usos separados:

1. **LLM de respaldo:** `ChatGoogleGenerativeAI` crea el cliente conversacional para el Agente SQL y el Response Analyzer cuando se configuran proveedor, modelo y credencial.
2. **Embeddings RAG:** `GoogleGenerativeAIEmbeddings` convierte preguntas y documentos en vectores usando `gemini-embedding-001`.

El uso de Gemini para embeddings no depende de que Gemini esté habilitado como LLM de respaldo; ambos utilizan la misma variable de credencial `GEMINI_API_KEY`, pero tienen configuración y funciones distintas.

## 3. Flujo completo de una pregunta

El flujo normal de una pregunta que produce un resultado SQL es el siguiente:

1. **Envío:** el usuario formula una pregunta en React o desde otro cliente HTTP. El cliente envía JSON a `POST /api/v1/queries`.
2. **Validación y trazabilidad:** FastAPI valida la pregunta. El middleware asigna un identificador de solicitud y prepara la observabilidad de la petición.
3. **Contexto estable:** el endpoint obtiene el CAG cargado en el ciclo de vida de la aplicación.
4. **Recuperación contextual:** `process_query()` invoca `retrieve_context()`. El retriever usa Gemini embeddings para buscar fragmentos en pgvector y devuelve contexto RAG, que puede estar vacío si no está disponible.
5. **Planificación:** el Agente SQL recibe pregunta, CAG y RAG; usa el proveedor principal configurado y, si se creó, el agente de respaldo.
6. **Exploración del modelo:** el toolkit obtiene metadatos de las tablas permitidas para que el agente relacione la pregunta con el esquema.
7. **Validación y consulta:** la propuesta SQL pasa por las reglas de `sql_executor.py`. Si se acepta, se ejecuta en transacción de solo lectura y se construye un `QueryResult` con SQL ejecutado, columnas, filas, duración y estado de truncamiento.
8. **Interpretación:** el servicio coloca las filas en `table_data` y llama al Response Analyzer con el mismo `QueryResult`. Si el primer proveedor falla, prueba el respaldo disponible.
9. **Visualización opcional:** una `ChartSpec` válida se envía al renderizador, que produce una imagen servida bajo `/charts`.
10. **Respuesta:** FastAPI devuelve el texto, SQL ejecutado, pasos visibles del agente, datos tabulares, campos del gráfico, errores y métricas de uso que pudieron recopilarse.

Si el agente falla o no produce un `QueryResult`, el servicio devuelve la respuesta del agente sin ejecutar el Analyzer. Si falla el Analyzer después de una consulta válida, se conserva la respuesta textual provisional del agente y se indica el error de análisis. Si falla solo el renderizado, la respuesta analítica se conserva sin imagen.

## 4. Contratos y endpoints

### `GET /api/v1/health`

Ejecuta una consulta de verificación de conexión a PostgreSQL y reporta el modelo LLM principal configurado. Un estado saludable confirma esa comprobación de base de datos; no garantiza disponibilidad de Groq, Gemini ni de la colección RAG.

### `POST /api/v1/queries`

Entrada esperada:

```json
{
  "question": "¿Qué productos generaron más ingresos?"
}
```

La respuesta sigue `QueryResponse`. Sus campos incluyen `question`, `answer`, `sql_query`, `steps`, `success`, `error`, `error_code`, `analysis_error`, `chart_url`, `chart_spec`, `table_data` y `metrics`. La presencia de datos SQL, gráfico y métricas depende de la ejecución y de los resultados de cada etapa.

## 5. Configuración que afecta a la arquitectura

Los valores predeterminados están en `backend/app/core/config.py`; `backend/.env.example` sirve como plantilla. Las credenciales reales se proporcionan en el entorno y no deben incluirse en documentación.

| Grupo | Variables principales | Efecto |
|---|---|---|
| PostgreSQL | `DATABASE_URL`, `DATABASE_ADMIN_URL`, `DB_SCHEMA` | Conexiones de runtime e ingesta; esquema del pool SQLAlchemy. |
| Proveedores LLM | `LLM_PROVIDER`, `LLM_MODEL`, `LLM_FALLBACK_PROVIDER`, `LLM_FALLBACK_MODEL`, `LLM_TEMPERATURE` | Clientes de chat y orden de fallback. |
| Credenciales | `GROQ_API_KEY`, `GEMINI_API_KEY` | Habilitan los clientes correspondientes; Gemini también necesita credencial para embeddings. |
| RAG | `EMBEDDING_MODEL`, `RAG_COLLECTION_NAME`, `RAG_TOP_K` | Modelo vectorial, colección y cantidad de fragmentos recuperados. |
| Ejecución SQL | `SQL_MAX_ROWS`, `SQL_STATEMENT_TIMEOUT_MS`, `SQL_MAX_REJECTED_ATTEMPTS`, `SQL_AGENT_MAX_ITERATIONS`, `SQL_AGENT_MAX_EXECUTION_TIME_SECONDS` | Límites de lectura y ejecución del agente. |
| Análisis | `RESPONSE_ANALYZER_MAX_ROWS` | Filas que recibe el Analyzer. |

## 6. Observabilidad y manejo de fallos

El middleware asigna un `request_id` y registra el estado y duración de cada solicitud. Los callbacks de los modelos y el ejecutor SQL registran información sobre llamadas, tokens disponibles, intentos y resultados. El contrato de métricas puede reportar valores nulos cuando los proveedores no entregan metadatos de uso; los costos requieren tarifas configuradas y son estimaciones.

La arquitectura tiene degradaciones explícitas:

- La recuperación RAG fallida registra el error y permite continuar con RAG vacío.
- La ausencia de credenciales LLM impide construir el cliente de ese proveedor; si no queda ninguno disponible, el agente no puede ejecutarse.
- Los errores de conexión SQL se distinguen de los errores generales del agente y pueden producir una respuesta de servicio no disponible.
- Un fallo del Analyzer no borra un resultado SQL exitoso ni la respuesta provisional del agente.
- Un fallo de gráfica no invalida el análisis textual.
- El healthcheck comprueba base de datos, no todos los servicios externos.

## 7. Límites de esta descripción

Esta descripción refleja el comportamiento implementado en el repositorio. No confirma que las credenciales externas sean válidas, que Neon esté disponible, que la colección RAG esté poblada o que los permisos de una base concreta estén bien configurados. Tampoco implica disponibilidad garantizada de los proveedores LLM.
