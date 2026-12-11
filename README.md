# TechStore AI Analytics

![TechStore AI Analytics Banner](docs/assets/banner.png)

Asistente de analítica conversacional para consultar en español el modelo analítico Gold de TechStore alojado en Neon PostgreSQL. El sistema combina una API FastAPI, un frontend React, recuperación de contexto (CAG + RAG), un agente SQL y un analizador de resultados.

## Tabla de contenidos

- [Características principales](#características-principales)
- [Arquitectura del sistema](#arquitectura-del-sistema)
- [Flujo de procesamiento de consultas](#flujo-de-procesamiento-de-consultas)
- [Modelo de datos](#modelo-de-datos)
- [Contexto y modelos de IA](#contexto-y-modelos-de-ia)
- [Stack tecnológico](#stack-tecnológico)
- [Estructura del proyecto](#estructura-del-proyecto)
- [Instalación y ejecución](#instalación-y-ejecución)
- [Variables de entorno](#variables-de-entorno)
- [Endpoints de la API](#endpoints-de-la-api)
- [Pruebas y calidad de código](#pruebas-y-calidad-de-código)
- [Documentación relacionada](#documentación-relacionada)

## Características principales

- Consultas en lenguaje natural sobre ventas, productos, clientes, sucursales, fechas, métodos de pago, devoluciones y garantías.
- Agente SQL con controles para validar y ejecutar consultas analíticas de solo lectura.
- Recuperación RAG desde `pgvector` y contexto estable de reglas de negocio (CAG).
- Response Analyzer para interpretar resultados y proponer visualizaciones.
- API REST documentada con Swagger UI y frontend React.
- Métricas de uso de LLM incluidas en la respuesta cuando el proveedor aporta metadatos suficientes.

## Arquitectura del sistema

![Arquitectura de TechStore AI Analytics](docs/arquitectura.svg)

- **Contexto (CAG + RAG):** proporciona reglas de negocio e información relevante para responder las preguntas.
- **Agente SQL:** interpreta las preguntas y genera consultas SQL.
- **Seguridad y ejecución SQL:** valida las consultas y controla su ejecución de solo lectura.
- **Response Analyzer y gráficas:** interpreta los resultados y genera respuestas y visualizaciones.

La API FastAPI recibe las solicitudes del frontend. Para responder, el backend utiliza el contexto y el agente SQL; cuando hay un resultado SQL válido, el Response Analyzer lo interpreta. Neon PostgreSQL aloja el modelo Gold y `pgvector` almacena los embeddings utilizados para recuperar contexto RAG.

## Flujo de procesamiento de consultas

1. El cliente envía `POST /api/v1/queries` con una pregunta.
2. La API valida la solicitud y el backend reúne el contexto estable del negocio y los fragmentos recuperados mediante RAG. Si falla la recuperación RAG, el código continúa sin ese contexto recuperado.
3. El Agente SQL consulta el esquema y propone una consulta. El ejecutor valida una sentencia de lectura contra la lista permitida de tablas y la ejecuta dentro de una transacción de solo lectura, con límite de tiempo y filas.
4. Si la consulta devuelve un resultado exitoso, el Response Analyzer genera una interpretación y una especificación de gráfico opcional a partir de ese resultado. El renderizador genera la imagen cuando la especificación es válida.
5. La API devuelve la respuesta, junto con SQL, pasos del agente, datos tabulares, información de gráfico, errores y métricas disponibles.

Los controles de aplicación complementan los permisos de PostgreSQL; no los sustituyen. El resultado del analyzer y la visualización pueden tener limitaciones si el resultado SQL se trunca o si el analyzer no puede procesar los datos.

## Modelo de datos

Neon PostgreSQL aloja el modelo analítico Gold. El esquema de trabajo predeterminado es `gold`, y el código del agente tiene una lista permitida de ocho tablas:

| Tipo | Tabla | Uso general |
|---|---|---|
| Hecho | `fact_sales` | Líneas de venta |
| Hecho | `fact_returns` | Eventos de devolución |
| Hecho | `fact_warranties` | Registros de garantías |
| Dimensión | `dim_product` | Productos y marcas |
| Dimensión | `dim_branch` | Sucursales |
| Dimensión | `dim_customer` | Clientes |
| Dimensión | `dim_date` | Fechas |
| Dimensión | `dim_payment_method` | Métodos de pago |

`pgvector`, en la misma instancia PostgreSQL configurada, almacena la colección de embeddings usada por la recuperación RAG. No forma parte de las ocho tablas Gold.

## Contexto y modelos de IA

| Componente | Proveedor | Modelo |
|---|---|---|
| Agente SQL principal | Groq | `openai/gpt-oss-120b` |
| Respaldo del Agente SQL | Gemini | `gemini-3.5-flash-lite` |
| Response Analyzer principal | Groq | `openai/gpt-oss-120b` |
| Respaldo del Response Analyzer | Gemini | `gemini-3.5-flash-lite` |
| Embeddings RAG | Gemini | `gemini-embedding-001` |

Gemini cumple dos funciones distintas: proveedor LLM de respaldo y generación de embeddings. El fallback de los componentes LLM depende de que el proveedor/modelo y su credencial estén configurados y disponibles.

El CAG aporta reglas estables de negocio cargadas desde `docs/business_rules.md`. En runtime, RAG recupera fragmentos de la colección vectorial. La ingesta existente utiliza `docs/database_schema.md`, `docs/glossary.md` y ejemplos SQL; no ingesta automáticamente todos los documentos de `docs/`.

## Stack tecnológico

| Área | Tecnología confirmada |
|---|---|
| Backend | Python, FastAPI, Uvicorn, Pydantic |
| Agentes y contexto | LangChain, Groq, Google Gemini |
| Base de datos | Neon PostgreSQL, SQLAlchemy, psycopg, pgvector |
| Validación SQL | SQLGlot |
| Visualizaciones backend | Matplotlib |
| Frontend | React, Vite, Recharts |
| Contenedores | Docker y Docker Compose |
| Calidad en CI | Ruff (lint y formato) |

Las dependencias Python están fijadas en `backend/requirements.txt`; las del frontend están declaradas en `frontend/package.json` y su lockfile. Los Dockerfiles usan Python 3.12 y Node 20, respectivamente.

## Estructura del proyecto

```text
techstore-ai-analytics/
├── backend/
│   ├── app/
│   │   ├── agents/       # Agente SQL, analyzer, modelos y gráficas
│   │   ├── api/          # Rutas FastAPI
│   │   ├── core/         # Configuración y observabilidad
│   │   ├── database/     # Conexión y ejecución SQL controlada
│   │   ├── rag/          # Ingesta y recuperación de contexto
│   │   └── services/     # Flujo de procesamiento de consultas
│   ├── eval/             # Benchmark y resultados guardados
│   ├── tests/            # Pruebas automatizadas
│   ├── .env.example      # Plantilla de variables
│   └── requirements.txt
├── docs/                 # Arquitectura, reglas, esquema y glosario
├── frontend/             # Aplicación React/Vite
├── docker-compose.yml
└── README.md
```

## Instalación y ejecución

### Opción recomendada: Docker Compose

1. Crea `backend/.env` a partir de `backend/.env.example` y configura las variables requeridas para tu entorno (ver [Variables de entorno](#variables-de-entorno)). No compartas el archivo con credenciales.
2. Desde la raíz del repositorio, construye y levanta los servicios:

   ```bash
   docker compose up --build
   ```

3. Abre el frontend en `http://localhost:3000`. La API queda publicada en `http://localhost:8000`; su documentación interactiva está en `http://localhost:8000/docs`.
4. Para detener los servicios, usa `Ctrl+C` y luego `docker compose down`.

Compose espera `backend/.env`, construye ambas imágenes y configura el frontend para acceder a la API a través del proxy Nginx.

### Ejecución local

El CI utiliza Python 3.12 y el Dockerfile del backend también se basa en Python 3.12. Para ejecutar localmente, instala las dependencias Python y Node/npm disponibles en tu entorno:

```bash
python -m venv .venv
```

Activa el entorno virtual y luego instala el backend:

```bash
# Windows PowerShell
.venv\Scripts\Activate.ps1
# Linux/macOS: source .venv/bin/activate
pip install -r backend/requirements.txt
```

Configura las variables del backend en `backend/.env`. Desde la raíz, inicia FastAPI:

```bash
uvicorn app.main:app --app-dir backend --reload
```

En otra terminal, instala y ejecuta el frontend:

```bash
cd frontend
npm ci
npm run dev
```

Vite muestra en la terminal la dirección local del frontend. El cliente usa por defecto `http://127.0.0.1:8000/api/v1`; se puede cambiar mediante `VITE_API_URL`.

### Preparar la colección RAG (si aún no está indexada)

La ingesta requiere `GEMINI_API_KEY` y una conexión PostgreSQL con permisos de escritura. El código usa `DATABASE_ADMIN_URL` si está definida; en caso contrario intenta `DATABASE_URL`. La colección se reemplaza durante la ingesta (`pre_delete_collection=True`), así que no ejecutes este proceso sobre una colección que debas conservar.

Con el entorno Python activo y desde la raíz del repositorio:

```powershell
$env:PYTHONPATH="backend"
python -m app.rag.ingest
```

Antes de la ingesta, la base debe tener disponible la extensión `vector`. La recuperación de runtime requiere acceso a la colección vectorial con `DATABASE_URL` y `GEMINI_API_KEY`. Los permisos concretos de PostgreSQL deben ser definidos por quien administra la base; no se incluyen credenciales aquí.

## Variables de entorno

La configuración se declara en `backend/app/core/config.py`; los valores de ejemplo están en `backend/.env.example`. `pydantic-settings` busca `.env` y `backend/.env`. No incluyas secretos reales en documentación o commits.

| Variable | Uso |
|---|---|
| `DATABASE_URL` | Conexión de runtime a PostgreSQL Gold y recuperación vectorial. El ejecutor requiere que la conexión use el rol `techstore_agent`. |
| `DATABASE_ADMIN_URL` | Opcional; conexión con permisos de escritura para ingesta RAG. |
| `DB_SCHEMA` | Esquema configurado para la conexión; predeterminado `gold`. |
| `GROQ_API_KEY` | Credencial para el proveedor Groq. |
| `GEMINI_API_KEY` | Credencial Gemini para LLM de respaldo y embeddings RAG. |
| `LLM_PROVIDER`, `LLM_MODEL` | Proveedor y modelo principales para los componentes LLM. |
| `LLM_FALLBACK_PROVIDER`, `LLM_FALLBACK_MODEL` | Proveedor y modelo secundarios. |
| `LLM_TEMPERATURE` | Temperatura compartida por los clientes de chat. |
| `EMBEDDING_MODEL` | Modelo de embeddings RAG. |
| `RAG_COLLECTION_NAME`, `RAG_TOP_K` | Nombre de colección vectorial y cantidad de fragmentos recuperados. |
| `SQL_MAX_ROWS`, `SQL_STATEMENT_TIMEOUT_MS` | Límites de filas y tiempo para ejecución SQL. |
| `SQL_MAX_REJECTED_ATTEMPTS`, `SQL_AGENT_MAX_ITERATIONS`, `SQL_AGENT_MAX_EXECUTION_TIME_SECONDS` | Límites del agente SQL. |
| `RESPONSE_ANALYZER_MAX_ROWS` | Máximo de filas entregadas al Response Analyzer. |
| `LLM_TOKEN_PRICING` | Opcional; tarifas por modelo para estimar costos. Sin tarifas suficientes, el costo reportado puede ser nulo. |
| `VITE_API_URL` | URL base de la API para el frontend; en desarrollo usa `http://127.0.0.1:8000/api/v1` por defecto. |

`LLM_API_KEY` también aparece en la configuración como compatibilidad opcional; para una configuración explícita usa las claves específicas de Groq y Gemini.

## Endpoints de la API

### `GET /api/v1/health`

Comprueba la conexión a PostgreSQL y devuelve el estado de la base y el modelo LLM principal configurado. No comprueba que todos los proveedores LLM o RAG estén disponibles.

### `POST /api/v1/queries`

Recibe una pregunta de entre 3 y 1000 caracteres:

```json
{
  "question": "¿Qué productos generaron más ingresos?"
}
```

La respuesta tipada puede incluir `answer`, `sql_query`, `steps`, `success`, errores, `chart_url`, `chart_spec`, `table_data` y `metrics`. Los campos opcionales dependen del resultado de la consulta y de las etapas que se hayan completado.

## Pruebas y calidad de código

El repositorio contiene pruebas `unittest` en `backend/tests/` y un benchmark de 20 preguntas en `backend/eval/`. Los resultados guardados están en `backend/eval/benchmark_report.md` y `backend/eval/benchmark_results.json`; consúltalos como un artefacto existente, no como garantía de rendimiento actual.

El workflow de GitHub Actions ejecuta Ruff para lint y formato; no ejecuta allí las pruebas ni el benchmark. Los comandos de calidad definidos por CI son:

```bash
ruff check backend
ruff format --check backend
```

## Documentación relacionada

- [Arquitectura](docs/architecture.md)
- [Esquema de base de datos](docs/database_schema.md)
- [Reglas de negocio](docs/business_rules.md)
- [Glosario](docs/glossary.md)
- [Métricas de uso de LLM](backend/LLM_USAGE_METRICS.md)
