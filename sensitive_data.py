"""Local spaCy checks for personal names entered during database creation."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

import spacy
from nicegui import ui
from spacy.language import Language
from spacy.tokens import Span

from logger_module import DatabAIseLogger

logger = DatabAIseLogger(__name__)


@dataclass(frozen=True)
class SensitiveFinding:
    field: str
    entity_type: str
    value: str


@lru_cache(maxsize=1)
def _nlp() -> Language:
    return spacy.load("de_core_news_sm")


_NAME_COMPONENT = re.compile(r"^[^\W\d_]+(?:[-’'][^\W\d_]+)*$", re.UNICODE)
_PERSON_FIELD = re.compile(r"\b(?:name|person|vorname|nachname)\b", re.IGNORECASE)
_SCHEMA_FIELD = re.compile(r"\b(?:tabelle|attribut)\b", re.IGNORECASE)


def _looks_like_person_name(text: str) -> bool:
    words = text.strip().split()
    if not 2 <= len(words) <= 4:
        return False

    for word in words:
        if not _NAME_COMPONENT.fullmatch(word):
            return False
        for component in re.split(r"[-’']", word):
            if not component or not component[0].isupper():
                return False
    return True


def _looks_like_person_entity(entity: Span, field: str) -> bool:
    tokens = [token for token in entity if not token.is_punct]
    if not tokens:
        return False
    if _SCHEMA_FIELD.search(field) and len(tokens) == 1:
        return False
    return all(token.pos_ == "PROPN" for token in tokens)


def check_sensitive_inputs(fields: Iterable[tuple[str, str]]) -> bool:
    """Show detected values and return whether input should be blocked."""

    try:
        findings = detect_sensitive_inputs(fields)
    except (ImportError, OSError) as error:
        logger.error(
            "The local spaCy German name-check model could not be initialized. "
            "Install spaCy and de_core_news_sm; see docs/installation.rst."
        )
        with ui.dialog() as dialog, ui.card(), ui.column():
            ui.label("Die lokale Prüfung auf Personennamen ist nicht verfügbar.")
            ui.label("Bitte installiere das spaCy-Sprachmodell de_core_news_sm und starte die Anwendung neu.")
            ui.label(str(error))
            ui.button("Ok", on_click=dialog.close)
        dialog.open()
        return False

    if not findings:
        return False

    with ui.dialog() as dialog, ui.card(), ui.column():
        ui.label("Personennamen erkannt. Bitte bearbeite die markierten Eingaben, bevor du fortfährst.")
        for finding in findings:
            ui.label(f"{finding.field} - {finding.entity_type}: {finding.value}")
        ui.button("Ok", on_click=dialog.close)
    dialog.open()
    return True


def detect_sensitive_inputs(fields: Iterable[tuple[str, str]]) -> list[SensitiveFinding]:
    """Return person-name findings for explicitly supplied user-input fields."""

    findings: list[SensitiveFinding] = []
    nlp = _nlp()
    for field, text in fields:
        if not text.strip():
            continue
        if _PERSON_FIELD.search(field) and _looks_like_person_name(text):
            findings.append(SensitiveFinding(field, "PER", text.strip()))
            continue
        for entity in nlp(text).ents:
            if entity.label_ != "PER":
                continue
            if not _looks_like_person_entity(entity, field):
                continue
            value = entity.text
            findings.append(SensitiveFinding(field, "PER", value))
    return findings
