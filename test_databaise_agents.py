"""Manually run DatabAIse agents with representative JSON presets."""

# pyright: reportPrivateUsage=false

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, MutableMapping, override

from nicegui import Client, ui
from pydantic import BaseModel

import databaise
import logger_module
import pages
from base_models import (
    Attribute,
    Course,
    CourseTableSelection,
    CourseTemplate,
    DatabaseStructure0,
    DatabaseStructure1,
    DatabaseStructure2,
    DatabaseStructure3,
    Table3,
)

PRESET_DIR = Path(__file__).parent / "test_presets"
logger = logger_module.create_logger("test_databaise_agents")


def _load_preset(name: str) -> str:
    return (PRESET_DIR / name).read_text(encoding="utf-8")


DATABASE0_PRESET = DatabaseStructure0.model_validate_json(_load_preset("database0.json"))
DATABASE1_PRESET = DatabaseStructure1.model_validate_json(_load_preset("database1.json"))
DATABASE2_PRESET = DatabaseStructure2.model_validate_json(_load_preset("database2.json"))
DATABASE3_PRESET = DatabaseStructure3.model_validate_json(_load_preset("database3.json"))
COURSE_TEMPLATE_PRESET = CourseTemplate.model_validate_json(_load_preset("course_template.json"))
SAMPLE_SOLUTIONS_PRESET = CourseTemplate.model_validate_json(_load_preset("sample_solutions.json"))


class TestDatabAIseAgentsPage(pages.Page, MutableMapping[str, Any]):

    @override
    def _nav_list_setter(self, val: None):
        self._nav_list = [pages.Pages.HOME, pages.Pages.TEST_AGENTS]

    @override
    def save_progress(self):
        pass

    @override
    def __init__(self, control_group: bool = False, client: Client | None = None):
        self.AGENT_RUNNERS: dict[str, tuple[str, Callable[[], Awaitable[object]]]] = {}
        self._agent_select_value: str = ""
        self._run_button_enabled: bool = True

        self._init_agent_runners()
        super().__init__(control_group=control_group, client=client)


    def _init_agent_runners(self):
        self.AGENT_RUNNERS = { # pyright: ignore[reportConstantRedefinition]
                "table-selection": (
                    "Course table selector",
                    lambda: databaise.course_select_tables(
                        DATABASE3_PRESET,
                        databaise.course_template_5,
                        5,
                    ),
                ),
                "sample-solutions": (
                    "Sample solution generator",
                    lambda: databaise.course_create_sample_solutions(DATABASE3_PRESET, COURSE_TEMPLATE_PRESET),
                ),
                "story": ("Story generator", self._run_story_generator),
                "exercises": ("Exercise generator", self._run_exercise_generator),
                "tables": (
                    "Table generator",
                    lambda: databaise.db_create_tables(
                        DATABASE0_PRESET.topic,
                        topic_context="Eine Bibliothek verwaltet ihren Bestand und die Ausleihe ihrer Medien.",
                    ),
                ),
                "attributes": ("Attribute generator", lambda: databaise.db_create_attributes(DATABASE0_PRESET)),
                "attribute-types": ("Attribute type generator", self._run_attribute_types_generator),
                "primary-keys": ("Primary key generator", self._run_primary_keys_generator),
                "relations": ("Relation generator", self._run_relations_generator),
                "fill": ("Database filler", self._run_database_filler),
            }


    @staticmethod
    async def _run_story_generator() -> Any:
        result = await databaise._run_agent(
            databaise._course_create_story_agent,
            DATABASE3_PRESET.model_dump_json(),
        )
        return result.final_output


    @staticmethod
    async def _run_exercise_generator() -> Any:
        story = (
            "In einer kleinen Bibliothek helfen ehrenamtliche Mitarbeiterinnen und Mitarbeiter "
            "dabei, Medien auszuleihen und neue Leserinnen zu beraten."
        )
        result = await databaise._run_agent(
            databaise._course_create_exercise_agent,
            f"story: '{story}'; SQL queries: '{SAMPLE_SOLUTIONS_PRESET.model_dump_json()}';",
        )
        return result.final_output


    @staticmethod
    async def _run_attribute_types_generator() -> Any:
        result = await databaise._run_agent(
            databaise._db_create_attribute_types_agent,
            DATABASE1_PRESET.model_dump_json(),
        )
        return result.final_output


    @staticmethod
    async def _run_primary_keys_generator() -> Any:
        result = await databaise._run_agent(
            databaise._db_create_primary_keys_agent,
            DATABASE2_PRESET.model_dump_json(),
        )
        return result.final_output


    @staticmethod
    async def _run_relations_generator() -> Any:
        result = await databaise._run_agent(
            databaise._db_create_relations_agent,
            DATABASE2_PRESET.model_dump_json(),
        )
        return result.final_output


    @staticmethod
    async def _run_database_filler() -> Any:
        return await databaise.db_fill(DATABASE2_PRESET)


    @staticmethod
    def _agent_inputs(agent_key: str) -> list[tuple[str, BaseModel | str]]:
        match agent_key:
            case "table-selection":
                return [
                    ("Datenbank", DATABASE3_PRESET),
                    ("Kursvorlage", databaise.course_template_5),
                ]
            case "sample-solutions":
                return [("Datenbank", DATABASE3_PRESET), ("Kursvorlage", COURSE_TEMPLATE_PRESET)]
            case "story":
                return [("Datenbank", DATABASE3_PRESET)]
            case "exercises":
                return [
                    ("Geschichte", ("In einer kleinen Bibliothek helfen ehrenamtliche Mitarbeiterinnen und Mitarbeiter "
                    "dabei, Medien auszuleihen und neue Leserinnen zu beraten.")),
                    ("Beispiellösungen", SAMPLE_SOLUTIONS_PRESET),
                ]
            case "tables" | "attributes":
                return [("Ausgangsdaten", f"Thema: {DATABASE0_PRESET.topic}")]
            case "attribute-types":
                return [("Ausgangsdaten", DATABASE1_PRESET)]
            case "primary-keys" | "relations" | "fill":
                return [("Ausgangsdaten", DATABASE2_PRESET)]
            case _:
                raise ValueError(f"Unknown agent: {agent_key}")


    def _render_database(self, 
                         database: DatabaseStructure0 | DatabaseStructure1 | DatabaseStructure2 | DatabaseStructure3
                         ) -> None:
        ui.label(f"Thema: {database.topic}").classes("text-subtitle1")

        if isinstance(database, DatabaseStructure0):
            with ui.row().classes("gap-2"):
                for table_name in database.tables:
                    ui.chip(table_name, icon="table_chart")
            return

        for table in database.tables:
            with ui.card().classes("w-full"):
                with ui.row():
                    ui.icon("table_chart")
                    ui.label(f"{table.name} · {len(table.attributes)} Spalten")
                if isinstance(database, DatabaseStructure1):
                    with ui.row().classes("gap-2"):
                        for attribute in table.attributes:
                            if isinstance(attribute, str):
                                ui.chip(attribute, icon="view_column")
                            else:
                                ui.chip(attribute.name, icon="view_column")
                    continue

                columns = [
                    {"name": "name", "label": "Spalte", "field": "name", "align": "left"},
                    {"name": "type", "label": "Typ", "field": "type", "align": "left"},
                    {"name": "key", "label": "Schlüssel", "field": "key", "align": "left"},
                ]
                rows: list[dict[str, str]] = []
                for attribute in table.attributes:
                    keys: list[str] = []
                    if isinstance(attribute, Attribute) and attribute.primary_key:
                        keys.append("PK")
                    if isinstance(attribute, Attribute) and attribute.foreign_key:
                        reference = ""
                        if attribute.foreign_ref_table_name and attribute.foreign_ref_attribute_name:
                            reference = f" → {attribute.foreign_ref_table_name}.{attribute.foreign_ref_attribute_name}"
                        keys.append(f"FK{reference}")
                    rows.append({
                        "name": attribute.name if isinstance(attribute, Attribute) else attribute,
                        "type": attribute.type.value if isinstance(attribute, Attribute) else "",
                        "key": ", ".join(keys),
                    })
                ui.table(columns=columns, rows=rows).classes("w-full")

                if isinstance(database, DatabaseStructure3):
                    assert isinstance(table, Table3)
                    data_columns: list[dict[str, str]] = [
                        {"name": attribute.name, "label": attribute.name, "field": attribute.name, "align": "left"}
                        for attribute in table.attributes
                    ]
                    entries = [
                        {
                            attribute.name: value
                            for attribute, value in zip(table.attributes, entry.data_points, strict=True)
                        }
                        for entry in table.data_entries[:8]
                    ]
                    ui.label(f"Beispieldaten ({min(8, len(table.data_entries))} von {len(table.data_entries)} Zeilen)") \
                        .classes("text-caption")
                    ui.table(columns=data_columns, rows=entries).classes("w-full")


    def _render_model(self, model: str | BaseModel) -> None:
        if isinstance(model, CourseTableSelection):
            ui.label("Ausgewählte Tabellen").classes("text-subtitle1")
            with ui.row().classes("gap-2"):
                for table_name in model.table_names:
                    ui.chip(table_name, icon="table_chart")
        elif isinstance(model, (DatabaseStructure0, DatabaseStructure1, DatabaseStructure2, DatabaseStructure3)):
            self._render_database(model)
        elif isinstance(model, CourseTemplate):
            ui.label(f"{len(model.exercise_solutions)} SQL-Beispiellösungen").classes("text-subtitle1")
            columns = [{'name': 'aufgabe', 'label': 'Aufgabe', 'field': 'aufgabe'},
                       {'name': 'typ', 'label': 'Typ', 'field': 'typ'},
                       {'name': 'query', 'label': 'Query', 'field': 'query'}]
            rows: list[dict[str, Any]] = [{'aufgabe': index, 
                                           'typ': 'Textaufgabe' if solution.text else 'Standard', 
                                           'query': solution.sql_query} 
                                for index, solution in enumerate(model.exercise_solutions, start=1)]
            ui.table(rows=rows, columns=columns)
        elif isinstance(model, Course):
            ui.label("Geschichte").classes("text-subtitle1")
            ui.label(model.story).classes("whitespace-pre-wrap")
            ui.label(f"{len(model.exercises)} Aufgaben").classes("text-subtitle1 q-mt-md")
            columns = [{'name': 'aufgabe', 'label': 'Aufgabe', 'field': 'aufgabe'},
                        {'name': 'query', 'label': 'Query', 'field': 'query', 
                            'align': 'left', 'style': 'text-wrap: wrap'}]
            rows: list[dict[str, Any]] = [{'aufgabe': index, 
                                            'query': exercise} 
                                for index, exercise in enumerate(model.exercises, start=1)]
            ui.table(rows=rows, columns=columns)
        elif isinstance(model, str):
            ui.label("Geschicht").classes("text-subtitle1")
            ui.label(model).classes("whitspace-pre-wrap")
        else:
            raise TypeError(f"Unsupported agent result type: {type(model).__name__}")


    @ui.page("/")
    def get_page(self) -> None:
        ui.label("DatabAIse-Agenten testen").classes("text-h4")
        ui.label("Wähle einen Agenten, prüfe die Testdaten und starte bei Bedarf eine Live-Anfrage."
                ).classes("text-subtitle1")

        ui.select(
            {key: name for key, (name, _) in self.AGENT_RUNNERS.items()},
            value=next(iter(self.AGENT_RUNNERS)),
            label="Agent",
            ).classes("w-full max-w-xl"
            ).on_value_change(lambda: self._result_panel.refresh(prompt_is_running=False, error=None, model=None)
            ).on_value_change(self._input_panel.refresh
            ).bind_value_to(self, "agent_select_value")
        ui.button("Agent starten", icon="play_arrow", on_click=self._run_agent
                 ).bind_enabled_from(self, "run_button_enabled")
        with ui.splitter(value=50).classes("w-full") as splitter:
            with splitter.before, ui.row().classes("items-center"):
                ui.label("Verwendete Testdaten").classes("text-h5")
                self._input_panel()
            with splitter.after, ui.row().classes("items-center"):
                ui.label("Agentenergebnis").classes("text-h5")
                self._result_panel(prompt_is_running=False, error=None, model=None)


    @ui.refreshable_method
    def _input_panel(self) -> None:
        with ui.column().classes("w-full"):
            for title, value in self._agent_inputs(self._agent_select_value):
                with ui.card().classes("w-full"), ui.expansion() as expansion:
                    with expansion.add_slot("header"):
                        ui.label(title).classes("text-h6")
                    if isinstance(value, str):
                        ui.label(value).classes("whitespace-pre-wrap")
                    else:
                        self._render_model(value)


    @ui.refreshable_method
    def _result_panel(self, prompt_is_running: bool, error: str | None, model: str | BaseModel | None) -> None:
        name, _ = self.AGENT_RUNNERS[self._agent_select_value]
        result_panel = ui.column().classes("w-full")

        if prompt_is_running:
            with result_panel:
                ui.spinner("dots", size="lg")
                ui.label(f"{name} wird ausgeführt …")
            return

        if model is None and error is None:
            with result_panel:
                ui.label("Kein Ergebnis zum anzeigen vorhanden.")
            return

        if model is None:
            with result_panel, ui.card().classes("w-full border-l-4 border-negative"):
                ui.label(f"{name} fehlgeschlagen").classes("text-h6 text-negative")
                ui.label(f"Error: {error}").classes("whitespace-pre-wrap")
            return

        with result_panel, ui.card().classes("w-full"):
            ui.label(f"Ergebnis: {name}").classes("text-h6")
            self._render_model(model)


    async def _run_agent(self):
        self._run_button_enabled = False
        self._result_panel.refresh(prompt_is_running=True, error=None, model=None)

        _, runner = self.AGENT_RUNNERS[self._agent_select_value]
        error: str | None = None
        model: str | BaseModel | None = None
        try:
            result = await runner()
            if self._agent_select_value == "story":
                if not isinstance(result, str):
                    raise TypeError(f"Expected a string result, got {type(result).__name__}")
            else:
                if not isinstance(result, BaseModel):
                    raise TypeError(f"Expected a Pydantic result, got {type(result).__name__}.")
            model = result
        except Exception as e:
            error = str(e)
            logger.exception("Agent %s failed", self._agent_select_value)
        finally:
            self._result_panel.refresh(prompt_is_running=False, error=error, model=model)
            self._run_button_enabled = True

    
    def __getitem__(self, key: str) -> Any:
        match key:
            case "agent_select_value":
                return self._agent_select_value
            case "run_button_enabled":
                return self._run_button_enabled
            case _:
                raise KeyError(f"{key} not found in TestDatabaiseAgentsPage.")


    def __setitem__(self, key: str, value: object) -> None:
        match key:
            case "agent_select_value":
                if isinstance(value, type(self._agent_select_value)):
                    self._agent_select_value = value
                else:
                    raise(TypeError(f"'{key}' has to be of type '{type(self._agent_select_value)}'."))
            case _:
                raise KeyError(f"{key} not found in TestDatabaiseAgentsPage.")


    def __delitem__(self, key: str):
        raise RuntimeError("TestDatabaiseAgentsPage cannot delete items in mapping!")


    def __iter__(self):
        yield "run_button_enabled"
        yield "agent_select_value"


    def __len__(self) -> int:
        return 2
