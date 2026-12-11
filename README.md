# TechStore AI Analytics

![TechStore AI Analytics Banner](docs/assets/banner.png)

Asistente de analítica conversacional impulsado por Inteligencia Artificial que permite consultar el **Data Warehouse de TechStore** (capa Gold en Neon PostgreSQL) utilizando lenguaje natural en español, con **interfaz web en React**, **visualización automática de gráficos** y **despliegue contenerizado con Docker Compose**.

El sistema combina **FastAPI**, un agente **Text-to-SQL en LangChain**, **RAG (*Retrieval-Augmented Generation*)** sobre **pgvector**, reglas de dominio (**CAG**), análisis ejecutivo optimizado y soporte **multi-proveedor LLM con fallback automático** (**Groq** como principal y **Google Gemini** como respaldo) para traducir preguntas de negocio en consultas SQL seguras de solo lectura, auditables y precisas.

---

## Tabla de Contenidos

- [Características Principales](#-características-principales)
- [Arquitectura del Sistema](#-arquitectura-del-sistema)
- [Flujo de Procesamiento de Consultas](#-flujo-de-procesamiento-de-consultas)
- [Modelo de Datos (Capa Gold — Esquema Estrella)](#-modelo-de-datos-capa-gold--esquema-estrella)
- [RAG + CAG y Estrategia Multi-LLM](#-rag--cag-y-estrategia-multi-llm)
- [Stack Tecnológico](#-stack-tecnológico)
- [Estructura del Proyecto](#-estructura-del-proyecto)
- [Configuración e Instalación](#-configuración-e-instalación)
- [Endpoints de la API](#-endpoints-de-la-api)
- [Calidad de Código y Convenciones](#-calidad-de-código-y-convenciones)

---

## Características Principales

- **Consultas en Lenguaje Natural (Text-to-SQL):** Traduce preguntas de negocio (ventas, ingresos, devoluciones, garantías, productos, sucursales, clientes y métodos de pago) a SQL PostgreSQL optimizado.
- **RAG con `pgvector` en Neon:** Indexa la documentación del Data Warehouse (`docs/`) y ejemplos curados *Pregunta → SQL* mediante `gemini-embedding-001` para recuperar dinámicamente las reglas y patrones más relevantes en cada consulta.
- **Seguridad y Solo Lectura:** Ejecución conectada con el rol restringido `techstore_agent` (únicamente permisos `SELECT`), `search_path` aislado (`gold, public`), introspección limitada a las 8 tablas Gold (`GOLD_TABLES`) y *guardrails* de dominio para rechazar preguntas fuera de alcance.
- **Alta Disponibilidad Multi-LLM + Callbacks:** Orquestación con **Groq (`openai/gpt-oss-120b`)** como modelo principal y **Google Gemini (`gemini-3.5-flash-lite`)** como respaldo automático mediante `.with_fallbacks()`, monitoreado con `AgentTelemetryCallback`.
- **Trazabilidad Completa:** Cada respuesta expone el análisis redactado en Markdown, la consulta SQL exacta generada y los pasos intermedios del razonamiento ReAct del agente.
- **Interfaz Web en React + Vite:** Panel analítico con pantalla de inicio de sesión (`LoginScreen`), gráficos interactivos (`Recharts` a partir de `chart_spec`), tablas de resultados (`table_data`), historial local, paleta de comandos (`Ctrl/⌘ K`) y medidor de consumo de tokens.
- **Despliegue con Docker Compose:** Orquestación lista para ejecutar **Backend (FastAPI)** y **Frontend (Nginx + proxy reverso `/api/`)** con un solo comando (`docker compose up -d --build`).
- **Observabilidad y Métricas LLM:** Registro estructurado de requests, latencias, llamadas al LLM, consumo de tokens y optimización de prompts en YAML.
- **Documentación Interactiva:** API REST tipada con Pydantic y Swagger UI automática en `/docs`.

---

## Arquitectura del Sistema

```mermaid
flowchart TB
    User["Usuario / Frontend React (Nginx :3000) / Swagger UI"]
    API["FastAPI (main.py + api/router.py)"]
    Health["GET /api/v1/health"]
    Queries["POST /api/v1/queries"]
    Service["Query Service (query_service.py)"]

    subgraph AI["Capa de Inteligencia Artificial"]
        Retriever["RAG Retriever (rag/retriever.py)\ngemini-embedding-001"]
        Prompt["System Prompt (agents/prompts.py)\nCAG + Guardrail + {rag_context}"]
        Agent["SQL Agent ReAct (agents/sql_agent.py)\ncreate_sql_agent + SQLDatabaseToolkit"]
        SQLGuard["sql_db_query controlada\nSQLGlot PostgreSQL + executor de solo lectura"]
        Callbacks["AgentTelemetryCallback (agents/callbacks.py)"]
        Primary["LLM Principal\nGroq: openai/gpt-oss-120b"]
        Fallback["LLM Respaldo (.with_fallbacks)\nGemini: gemini-3.5-flash-lite"]
    end

    subgraph DB["Neon PostgreSQL (techstore)"]
        Gold["Esquema gold (Solo lectura)\n3 Fact Tables + 5 Dim Tables"]
        PgVector["Esquema public (pgvector)\nlangchain_pg_collection / embedding"]
    end

    Docs["Documentación & Ejemplos\ndocs/*.md + rag/examples.py"]
    Ingest["Script de Ingesta (rag/ingest.py)"]

    User --> API
    API --> Health --> Gold
    API --> Queries --> Service --> Retriever
    Retriever -->|SELECT similitud coseno| PgVector
    Retriever -->|Top-K contexto| Prompt
    Prompt --> Agent
    Agent <--> Callbacks
    Agent --> SQLGuard
    SQLGuard -->|SELECT validado| Gold
    Gold -->|QueryResult| SQLGuard
    Agent --> Primary
    Primary -.->|Error / Rate limit| Fallback
    Agent -->|Introspeccion de esquema| Gold
    Docs --> Ingest -->|Embeddings admin única vez| PgVector
```

### Separación por Capas

1. **Capa de Presentación / API (`app/main.py`, `app/api/`):** Recibe peticiones HTTP, valida el payload con Pydantic (`QueryRequest`), aplica CORS y enruta hacia la capa de servicios.
2. **Capa de Servicios (`app/services/`):** Desacopla la lógica HTTP de la lógica de IA (`process_query`).
3. **Capa RAG (`app/rag/`):**
   - **Ingesta (`ingest.py`):** Se ejecuta bajo demanda para dividir `docs/*.md` y `examples.py` en *chunks*, vectorizarlos con `gemini-embedding-001` y almacenarlos en `pgvector`.
   - **Recuperación (`retriever.py`):** Consulta los fragmentos más cercanos por similitud coseno en tiempo de ejecución sin usar credenciales administrativas.
4. **Capa de Agentes (`app/agents/`):** Construye los ejecutores de LangChain cacheados (`@lru_cache`), inyecta el contexto RAG + reglas de dominio, ejecuta el ciclo ReAct y normaliza la respuesta en `QueryResponse`.
5. **Capa de Datos (`app/database/`):** Gestiona el pool de conexiones SQLAlchemy hacia Neon (`pool_pre_ping=True`, `pool_size=5`), fija `SET search_path TO gold, public` por conexión y expone únicamente `GOLD_TABLES` al agente.

---

## Flujo de Procesamiento de Consultas

1. El cliente envía `POST /api/v1/queries` con `{"question": "..."}`.
2. `retrieve_context(question)` vectoriza la pregunta con `gemini-embedding-001` y obtiene los `k=4` fragmentos más relevantes desde `pgvector` (reglas de negocio + ejemplos SQL similares).
3. `sql_agent.py` inyecta esos fragmentos en `{rag_context}` dentro de `TECHSTORE_SYSTEM_PROMPT`.
4. El agente inicia el loop **ReAct** con `Groq` (o salta automáticamente a `Gemini` si ocurre un error o límite de cuota):
   - `sql_db_list_tables`: verifica las 8 tablas de `gold`.
   - `sql_db_schema`: inspecciona columnas y filas de muestra.
   - `sql_db_query_checker`: revisa la consulta como apoyo al agente.
   - `sql_db_query`: herramienta propia que crea `SQLPlan`, valida con SQLGlot y ejecuta en una transaccion PostgreSQL de solo lectura. Devuelve `QueryResult` al agente y permite corregir rechazos dentro del limite configurado.
5. `AgentTelemetryCallback` registra en logs cada llamada, fallo y modelo utilizado.
6. El agente produce una respuesta natural provisional. Si ejecuta varias consultas correctamente, `sql_query` y la grafica usan la ultima ejecucion exitosa; charts consume su `QueryResult` y no vuelve a consultar Neon.
7. La API devuelve `QueryResponse` con `question`, `answer`, `sql_query`, `steps`, `success`, `error`, `analysis_error`, `chart_url`, `chart_spec` y `table_data` (`columns` y `rows` del último `QueryResult` ejecutado). `chart_url` conserva la imagen de respaldo del servidor.

La herramienta SQL acepta una sentencia PostgreSQL de lectura, limita las tablas a `GOLD_TABLES`, rechaza escrituras, bloqueos, funciones no autorizadas y sentencias multiples, y ejecuta con `SET TRANSACTION READ ONLY` y `statement_timeout`. El limite de filas se aplica al resultado recuperado, sin reescribir el SELECT; el agente recibe un aviso cuando se trunca. Estos controles complementan los permisos reales de PostgreSQL, no los sustituyen.

### Response Analyzer

Tras una ejecucion SQL exitosa, el Response Analyzer interpreta los datos y puede producir una `ChartSpec` opcional. El Analyzer elige la visualizacion en la misma llamada LLM que redacta el analisis; Pydantic valida el contrato y el Analyzer comprueba que sus columnas y datos sean utilizables. `render_chart` solo dibuja la especificacion recibida. Si no hay decision o falla el renderizado, la respuesta textual se conserva sin marcar error SQL o de analisis.

---

## Modelo de Datos (Capa Gold — Esquema Estrella)

El agente opera únicamente sobre las 8 tablas ubicadas en el esquema `gold`:

| Tipo | Tabla | Descripción |
|---|---|---|
| **Hecho** | `fact_sales` | Líneas de detalle de ventas (`sale_id`, `quantity`, `line_subtotal_amount`, `line_discount_amount`, claves foráneas). |
| **Hecho** | `fact_returns` | Eventos de devoluciones (`after_sales_id`, `returned_quantity`, `refund_amount`, etc.). |
| **Hecho** | `fact_warranties` | Solicitudes y resoluciones de garantías (`after_sales_id`, `warranty_type`, `status`, etc.). |
| **Dimensión** | `dim_product` | Catálogo de productos y marcas (`product_id`, `category`, `brand_name`, precios, estado). |
| **Dimensión** | `dim_branch` | Sucursales (`branch_id`, `branch_name`, `city`, `department`, `status`). |
| **Dimensión** | `dim_customer` | Clientes (`customer_id`, datos de contacto, ubicación, estado). |
| **Dimensión** | `dim_date` | Dimensión calendario (`date_sk` entero `YYYYMMDD`, `year`, `month`, `quarter`, etc.). |
| **Dimensión** | `dim_payment_method` | Métodos de pago (`payment_method_id`, `payment_method_name`, `status`). |

### Reglas de Negocio Clave Aplicadas vía RAG + CAG
- Conteo de ventas únicas con `COUNT(DISTINCT sale_id)` (nunca `COUNT(*)` sobre `fact_sales`).
- Ingresos comerciales calculados con `SUM(line_subtotal_amount)` y unidades con `SUM(quantity)`.
- Exclusión de registros desconocidos (`WHERE <id> <> -1`).
- Prohibición de `JOIN` directo entre tablas de hechos (`fact_sales`, `fact_returns`, `fact_warranties`); se calculan mediante **CTEs (`WITH`)** independientes.
- Restricción de dominio: preguntas ajenas al negocio de TechStore son rechazadas sin ejecutar SQL.

---

## RAG + CAG y Estrategia Multi-LLM

- **CAG (*Context-Augmented Generation*):** Reglas fijas en `prompts.py` sobre comportamiento, idioma español, verificación con datos reales y restricción de dominio.
- **RAG (*Retrieval-Augmented Generation*):** Base vectorial en Neon (`pgvector 0.8.7`) alimentada desde `docs/business_rules.md`, `docs/database_schema.md`, `docs/glossary.md` y `backend/app/rag/examples.py`.
- **Resiliencia Multi-LLM:**
  - **Primario:** Groq (`openai/gpt-oss-120b`, `temperature=0.0`).
  - **Respaldo:** Google Gemini (`gemini-3.5-flash-lite`) mediante `.with_fallbacks()`.
  - **Normalización:** `_extract_answer_text()` unifica tanto cadenas simples de Groq como bloques estructurados de Gemini en un único `str` válido para Pydantic.

---

## Stack Tecnológico

| Área | Tecnología |
|---|---|
| **Lenguaje** | Python 3.11+ |
| **Framework API** | FastAPI + Uvicorn |
| **Validación y Config** | Pydantic v2 + `pydantic-settings` |
| **Orquestación IA** | LangChain (`langchain-community`, `langchain-core`) |
| **LLMs & Embeddings** | `langchain-groq` (`openai/gpt-oss-120b`) + `langchain-google-genai` (`gemini-3.5-flash-lite`, `gemini-embedding-001`) |
| **Base de Datos & Vector Store** | Neon PostgreSQL + SQLAlchemy + `psycopg` v3 + `langchain-postgres` (`pgvector`) |
| **Calidad de Código** | Ruff (linter + formatter) |

---

## Estructura del Proyecto

```text
techstore-ai-analytics/
├── .github/                      # Workflows CI (Ruff lint & format check)
├── backend/
│   ├── .env.example              # Plantilla de variables de entorno
│   ├── requirements.txt          # Dependencias del backend
│   └── app/
│       ├── main.py               # Punto de entrada FastAPI y CORS
│       ├── core/
│       │   └── config.py         # Configuración con pydantic-settings
│       ├── api/
│       │   ├── router.py         # Router centralizado (/api/v1)
│       │   └── routes/
│       │       ├── health.py     # GET /api/v1/health
│       │       └── queries.py    # POST /api/v1/queries
│       ├── schema/
│       │   └── query.py          # Modelos QueryRequest, QueryResponse, AgentStep
│       ├── services/
│       │   └── query_service.py  # Lógica de servicio hacia el agente
│       ├── database/
│       │   ├── connection.py     # Engine SQLAlchemy, search_path y SQLDatabase
│       │   └── tables.py         # Lista blanca GOLD_TABLES
│       ├── agents/
│       │   ├── sql_agent.py      # Agente SQL, multi-LLM fallback y normalización
│       │   ├── prompts.py        # System prompt (CAG + guardrail + RAG)
│       │   ├── callbacks.py      # AgentTelemetryCallback (observabilidad LLM)
│       │   └── response_config.yaml # Configuración declarativa de formato/gráficos
│       └── rag/
│           ├── __init__.py
│           ├── examples.py       # Ejemplos curados Pregunta -> SQL
│           ├── ingest.py         # Indexación de docs y ejemplos en pgvector
│           └── retriever.py      # Búsqueda por similitud en runtime
├── docs/
│   ├── business_rules.md         # Reglas de negocio (BR-001 a BR-120)
│   ├── database_schema.md        # Diccionario técnico del esquema estrella
│   └── glossary.md               # Glosario técnico y de negocio
├── docker-compose.yml
├── pyproject.toml                # Configuración de Ruff
└── README.md
```

---

## Configuración e Instalación

### 1. Clonar el repositorio y crear entorno virtual

```bash
git clone https://github.com/DavidMaldonado0828/techstore-ai-analytics.git
cd techstore-ai-analytics

python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# Linux/macOS:
# source .venv/bin/activate

pip install -r backend/requirements.txt
```

### 2. Configurar variables de entorno

Copia `backend/.env.example` a `backend/.env` y completa tus credenciales (nunca subas `.env` al repositorio):

```env
APP_NAME=TechStore AI Analytics
APP_ENV=development

# Neon PostgreSQL (usuario de solo lectura techstore_agent)
DATABASE_URL=postgresql+psycopg://techstore_agent:PASSWORD@HOST.neon.tech/techstore?sslmode=require
# Solo necesaria para la ingesta inicial de RAG (usuario admin)
DATABASE_ADMIN_URL=
DB_SCHEMA=gold

# LÃ­mites del agente SQL
SQL_MAX_ROWS=500
SQL_STATEMENT_TIMEOUT_MS=10000
SQL_MAX_REJECTED_ATTEMPTS=3
SQL_AGENT_MAX_ITERATIONS=10
SQL_AGENT_MAX_EXECUTION_TIME_SECONDS=120
RESPONSE_ANALYZER_MAX_ROWS=100

# RAG (pgvector + Gemini Embeddings)
EMBEDDING_MODEL=gemini-embedding-001
RAG_COLLECTION_NAME=techstore_rag
RAG_TOP_K=4

# Proveedores y modelos LLM (Principal + Respaldo)
LLM_PROVIDER=groq
LLM_MODEL=openai/gpt-oss-120b
LLM_FALLBACK_PROVIDER=gemini
LLM_FALLBACK_MODEL=gemini-3.5-flash-lite
LLM_TEMPERATURE=0.0

# API Keys
GROQ_API_KEY=gsk_...
GEMINI_API_KEY=...
```

Las mÃ©tricas de consumo LLM y sus limitaciones se describen en
[backend/LLM_USAGE_METRICS.md](backend/LLM_USAGE_METRICS.md).

### 3. Habilitar `pgvector` e ingestar conocimiento RAG (una sola vez)

1. En el **SQL Editor de Neon** (con usuario administrador):
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
2. Ejecuta la ingesta desde la raíz del proyecto (pasando tu URL admin):
   ```powershell
   $env:DATABASE_ADMIN_URL="postgresql://ADMIN_USER:PASSWORD@HOST.neon.tech/techstore?sslmode=require"
   $env:PYTHONPATH="backend"
   python -m app.rag.ingest
   ```
3. Otorga permiso de lectura al usuario del agente sobre las tablas vectoriales en `public`:
   ```sql
   GRANT SELECT ON TABLE public.langchain_pg_collection, public.langchain_pg_embedding TO techstore_agent;
   ```

### 4. Ejecutar el servidor FastAPI

```bash
uvicorn app.main:app --app-dir backend --reload
```

Accede a la documentación interactiva en:
- **Swagger UI:** `http://127.0.0.1:8000/docs`
- **Root:** `http://127.0.0.1:8000/`

### 5. Ejecutar el frontend React

```bash
cd frontend
npm install
npm run dev
```

El cliente usa `http://127.0.0.1:8000/api/v1` por defecto. Para apuntarlo a otra instancia, crea `frontend/.env.local` con `VITE_API_URL=https://tu-api/api/v1`.

---

## Endpoints de la API

### `GET /api/v1/health`
Verifica la conectividad con Neon PostgreSQL (usuario, base de datos, esquema activo y versión) y reporta el modelo LLM principal configurado.

### `POST /api/v1/queries`
Recibe una pregunta en lenguaje natural (`3` a `1000` caracteres):

```json
{
  "question": "¿Cómo se comparan las ventas y devoluciones por categoría?"
}
```

Retorna un objeto `QueryResponse`:

```json
{
  "question": "¿Cómo se comparan las ventas y devoluciones por categoría?",
  "answer": "Respuesta analítica en Markdown...",
  "sql_query": "WITH sales_by_cat AS (...) SELECT ...",
  "steps": [
    {
      "step_number": 1,
      "action": "sql_db_list_tables",
      "action_input": {},
      "observation": "dim_branch, dim_customer, ..."
    }
  ],
  "success": true,
  "error": null,
  "chart_url": null
}
```

---

## Calidad de Código y Convenciones

Antes de cada commit se ejecutan las verificaciones de **Ruff** (enlazadas también en GitHub Actions):

```bash
ruff check backend
ruff format --check backend
```

El proyecto sigue **Conventional Commits** (`feat:`, `fix:`, `chore:`, `docs:`, `ci:`) y flujo de ramas hacia `develop` mediante Pull Requests.
