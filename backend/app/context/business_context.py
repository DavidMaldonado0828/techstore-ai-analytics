import hashlib
import re
from pathlib import Path

from app.agents.prompts import load_prompts_config
from app.contracts.context import StableBusinessContext

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BUSINESS_RULES_PATH = PROJECT_ROOT / "docs" / "business_rules.md"

# Secciones normativas y duraderas; las guías extensas quedan para recuperación RAG.
STABLE_RULE_IDS = (
    "BR-003",
    "BR-005",
    "BR-012",
    "BR-014",
    "BR-016",
    "BR-017",
    "BR-018",
    "BR-044",
    "BR-051",
    "BR-052",
    "BR-054",
    "BR-061",
    "BR-071",
    "BR-082",
    "BR-100",
    "BR-101",
    "BR-102",
    "BR-103",
    "BR-120",
)
RULE_HEADING = re.compile(r"^##\s+(BR-\d{3})\.\s+.+$")


def _extract_rule_sections(markdown: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current_rule: str | None = None

    for line in markdown.splitlines():
        heading = RULE_HEADING.match(line)
        if heading:
            current_rule = heading.group(1)
            sections.setdefault(current_rule, []).append(line)
        elif current_rule:
            if line.startswith("## ") or line.startswith("# "):
                current_rule = None
            else:
                sections[current_rule].append(line)

    return {rule_id: "\n".join(lines).strip() for rule_id, lines in sections.items()}


def load_stable_business_context(
    source_path: Path = BUSINESS_RULES_PATH,
) -> StableBusinessContext:
    """Valida reglas en docs/business_rules.md y construye el CAG compacto desde YAML."""
    if not source_path.is_file():
        raise RuntimeError(f"No existe la fuente obligatoria de CAG: {source_path}")

    source_text = source_path.read_text(encoding="utf-8").strip()
    if not source_text:
        raise RuntimeError(f"La fuente obligatoria de CAG está vacía: {source_path}")

    sections = _extract_rule_sections(source_text)
    missing = [rule_id for rule_id in STABLE_RULE_IDS if rule_id not in sections]
    if missing:
        raise RuntimeError(
            "La fuente de CAG no contiene las secciones obligatorias: "
            + ", ".join(missing)
        )

    compact_map = load_prompts_config().get("cag_compact_rules", {})
    content = "\n".join(
        f"- {rule_id}: {compact_map[rule_id]}"
        if rule_id in compact_map
        else sections[rule_id]
        for rule_id in STABLE_RULE_IDS
    )
    if not content.strip():
        raise RuntimeError("No se pudo construir contenido válido para el CAG")

    version = hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]
    try:
        source = source_path.resolve().relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        source = source_path.name

    return StableBusinessContext(content=content, version=version, source=source)
