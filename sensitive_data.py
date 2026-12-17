"""Presidio-based checks for sensitive values entered during database creation."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from nicegui import ui
from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import NlpEngineProvider

import logger_module

logger: logging.Logger = logger_module.create_logger(__name__)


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
    return AnalyzerEngine(nlp_engine=provider.create_engine(), supported_languages=["en"])


def check_sensitive_inputs(fields: Iterable[tuple[str, str]]) -> bool:
    """Show detected values and return whether input should be blocked."""

    try:
        findings = detect_sensitive_inputs(fields)
    except (ImportError, OSError) as error:
        logger.exception("Presidio could not be initialized.")
        with ui.dialog() as dialog, ui.card(), ui.column():
            ui.label("Die Prüfung auf sensible Daten ist nicht verfügbar.")
            ui.label("Bitte installiere das spaCy-Sprachmodell en_core_web_sm und starte die Anwendung neu.")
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
        results = analyzer.analyze(text=text, language="de")
        findings.extend(
            SensitiveFinding(field, result.entity_type, text[result.start:result.end])
            for result in results
        )
    return findings
