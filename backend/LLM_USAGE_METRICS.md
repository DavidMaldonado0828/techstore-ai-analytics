# Métricas de consumo LLM

La API agrega consumo a partir de metadatos de uso que el proveedor devuelve al
finalizar cada llamada. No tokeniza prompts localmente ni hace llamadas
adicionales. Cada registro queda asociado a la petición y al componente
`sql_agent` o `response_analyzer`.

## Campos y disponibilidad

- `llm_calls` cuenta intentos de llamada observados por los callbacks, incluso
  cuando terminan en error. `llm_call_details` conserva una entrada por intento.
- `input_tokens`, `output_tokens` y `total_tokens` se presentan como `null` si
  falta información fiable. `usage_available` solo es verdadero cuando se
  recibieron ambos conteos de entrada y salida. El total usa el valor del
  proveedor o la suma de esos dos conteos reportados.
- `llm_by_component` agrega llamadas por SQL Agent y Analyzer. Si alguna llamada
  del componente no entrega uso, el total agregado de tokens de ese componente
  queda `null` para no presentar una suma parcial como total real.
- `llm_models` y los detalles de llamada identifican proveedor y modelo cuando
  el adaptador LangChain permite reconocerlos. Un proveedor/modelo desconocido
  no se usa para calcular costo.
- `estimated_cost_usd` es `null` salvo que los tokens necesarios y tarifas
  específicas del proveedor/modelo estén configurados. Si la respuesta indica
  tokens cacheados o de razonamiento, también deben configurarse sus tarifas
  antes de estimar costo. Los importes son estimaciones, no facturación oficial.

## Configurar tarifas

`LLM_TOKEN_PRICING` es un objeto JSON indexado por `proveedor/modelo` exactos,
normalizados a minúsculas. Las tarifas son USD por millón de tokens. No hay
tarifas predeterminadas; consultar y actualizar los valores según la lista de
precios vigente del proveedor y el modelo concreto.

```dotenv
LLM_TOKEN_PRICING={"proveedor/modelo-exacto":{"input_usd_per_million":<tarifa-vigente>,"output_usd_per_million":<tarifa-vigente>}}
```

Reemplace los marcadores por números de la tarifa vigente del modelo; no copie
los marcadores literalmente. Para modelos con tokens cacheados o de razonamiento, también se
pueden configurar `cached_input_usd_per_million` y
`reasoning_usd_per_million`. Si el proveedor reporta esos tokens y falta la
tarifa correspondiente, el costo queda `null`.

## Límites de los proveedores configurados

- **Groq:** el endpoint Chat Completions devuelve `usage` con `prompt_tokens`,
  `completion_tokens` y `total_tokens`; los metadatos pueden faltar si no se
  completa una respuesta. Los detalles de tokens cacheados dependen del modelo
  y de la respuesta. El cálculo de costo queda deshabilitado si existe uso
  cacheado y no se configuró su tarifa. [Referencia de uso de la API Groq](https://console.groq.com/docs/api-reference).
- **Gemini:** LangChain expone `usage_metadata` normalizado, que puede contener
  tokens de entrada, salida, total, caché y razonamiento. La disponibilidad de
  campos depende del modelo y de la respuesta; los campos ausentes no se
  reconstruyen a partir del texto. Los tokens cacheados y de razonamiento
  requieren tarifas propias para calcular costo. [Documentación de Gemini sobre uso y conteo de tokens](https://ai.google.dev/gemini-api/docs/tokens).

En ambos casos la integración instalada de LangChain determina cómo expone los
metadatos originales. Las métricas reflejan los valores que llegan al callback;
no sustituyen el reporte de uso o la factura del proveedor.
