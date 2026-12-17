"""Presidio-based checks for sensitive values entered during database creation."""

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from nicegui import ui
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import NlpEngineProvider

import logger_module

logger: logging.Logger = logger_module.create_logger(__name__)

_PERSONAL_DATA_ENTITIES = (
    "PERSON",
    "PHONE_NUMBER",
    "EMAIL_ADDRESS",
    "IBAN_CODE",
    "CREDIT_CARD",
    "IP_ADDRESS",
)

_GENERAL_PERSON_TERMS = frozenset({
    "account",
    "accounts",
    "adresse",
    "bewertungen",
    "benutzer",
    "benutzerbewertungen",
    "bibliothek",
    "book",
    "books",
    "buch",
    "bücher",
    "customer",
    "customers",
    "data",
    "database",
    "daten",
    "datenbank",
    "details",
    "eintrag",
    "einträge",
    "email",
    "e-mail",
    "hotel",
    "kunde",
    "kunden",
    "library",
    "libraries",
    "list",
    "liste",
    "meine",
    "my",
    "name",
    "produkt",
    "produkte",
    "product",
    "products",
    "record",
    "records",
    "review",
    "reviews",
    "student",
    "students",
    "table",
    "tables",
    "tabelle",
    "tabellen",
    "telefon",
    "telefonnummer",
    "user",
    "users",
})


@dataclass(frozen=True)
class SensitiveFinding:
    field: str
    entity_type: str
    value: str


@lru_cache(maxsize=1)
def _analyzer() -> AnalyzerEngine:
    provider = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "de", "model_name": "de_core_news_sm"}],
        }
    )
    return AnalyzerEngine(nlp_engine=provider.create_engine(), supported_languages=["de"])


def check_sensitive_inputs(fields: Iterable[tuple[str, str]]) -> bool:
    """Show detected values and return whether input should be blocked."""

    try:
        findings = detect_sensitive_inputs(fields)
    except (ImportError, OSError) as error:
        logger.exception("Presidio could not be initialized.")
        with ui.dialog() as dialog, ui.card(), ui.column():
            ui.label("Die Prüfung auf sensible Daten ist nicht verfügbar.")
            ui.label("Bitte installiere das spaCy-Sprachmodell de_core_news_sm und starte die Anwendung neu.")
            ui.label(str(error))
            ui.button("Ok", on_click=dialog.close)
        dialog.open()
        return True

    if not findings:
        return False

    with ui.dialog() as dialog, ui.card(), ui.column():
        ui.label("Sensible Daten erkannt. Bitte bearbeite die markierten Eingaben, bevor du fortfährst.")
        for finding in findings:
            ui.label(f"{finding.field} - {finding.entity_type}: {finding.value}")
        ui.button("Ok", on_click=dialog.close)
    dialog.open()
    return True


def detect_sensitive_inputs(fields: Iterable[tuple[str, str]]) -> list[SensitiveFinding]:
    """Return Presidio findings for explicitly supplied user-input fields."""

    findings: list[SensitiveFinding] = []
    analyzer = _analyzer()
    for field, text in fields:
        if not text.strip():
            continue
        results = analyzer.analyze(
            text=text,
            language="de",
            entities=list(_PERSONAL_DATA_ENTITIES),
        )
        for result in results:
            value = text[result.start:result.end]
            if result.entity_type == "PERSON" and _is_general_person_term(value):
                continue
            findings.append(SensitiveFinding(field, result.entity_type, value))
    return findings


def _is_general_person_term(value: str) -> bool:
    words = set(re.findall(r"[^\W_]+", value.casefold()))
    return bool(words) and words <= _GENERAL_PERSON_TERMS
