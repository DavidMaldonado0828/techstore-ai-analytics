import json
from functools import lru_cache
from pathlib import Path

import yaml

from app.contracts.context import RetrievedContext

PROMPTS_CONFIG_PATH = Path(__file__).resolve().parent / "prompts_config.yaml"


@lru_cache(maxsize=1)
def load_prompts_config() -> dict:
    if not PROMPTS_CONFIG_PATH.exists():
        return {}
    return yaml.safe_load(PROMPTS_CONFIG_PATH.read_text(encoding="utf-8")) or {}


AGENT_INSTRUCTIONS = (
    load_prompts_config().get("sql_agent", {}).get("system_instructions", "").strip()
)

TECHSTORE_SYSTEM_PROMPT = (
    AGENT_INSTRUCTIONS
    + "\n\nCONTEXTO ESTABLE (CAG, versión {cag_version}, fuente {cag_source}):\n"
    + "{stable_business_context}"
    + "\n\nCONTEXTO RECUPERADO (RAG, fragmentos con sus fuentes):\n{rag_context}"
)


def format_retrieved_context(context: RetrievedContext) -> str:
    """Formatea cada fragmento sin perder su fuente ni sus metadatos."""
    if not context.items:
        return "Sin fragmentos RAG recuperados para esta pregunta."

    return "\n\n---\n\n".join(
        "[Fragmento {index} | fuente: {source} | metadatos: {metadata}]\n{content}".format(
            index=index,
            source=item.source,
            metadata=json.dumps(item.metadata, ensure_ascii=False, sort_keys=True),
            content=item.content,
        )
        for index, item in enumerate(context.items, start=1)
    )
