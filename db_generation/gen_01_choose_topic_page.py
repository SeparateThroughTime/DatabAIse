"""Module for Page where user can choose a topic."""
from collections.abc import MutableMapping
from typing import Any, override

from nicegui import Client, app, events, ui

import pages
import sensitive_data


class ChooseTopicPage(pages.Page, MutableMapping[str, Any]):

    def __init__(self, control_group: bool = False, client: Client | None = None):
        self._topic_input_value: str = ""
        self._topic_context_input_value: str = ""

        super().__init__(control_group=control_group, client=client)


    def _nav_list_setter(self, val: None):
        self._nav_list = pages.generate_dynamic_db_generation_nav_list(pages.Pages.CHOOSE_TOPIC)


    @override
    def save_progress(self):
        build = pages.load_user_storage("database_build", dict[str, Any])
        build[pages.Pages.CHOOSE_TOPIC] = str(self._topic_input_value or "").strip()
        build["topic_context"] = str(self._topic_context_input_value or "").strip()


    @override
    def get_page(self) -> None:
        """Function to build the page"""

        if not "database_build" in app.storage.user or self.prompt:
            app.storage.user["database_build"] = {}

        topic: str | None = None
        topic_context = ""
        if pages.Pages.CHOOSE_TOPIC in app.storage.user["database_build"]:
            build = pages.load_user_storage("database_build", dict[str, Any])
            topic = build[pages.Pages.CHOOSE_TOPIC]
            topic_context = str(build.get("topic_context", ""))

        with pages.MainCard(), ui.column():
            ui.markdown("Thema der Datenbank")
            ui.label("Gib das Thema und den gewünschten inhaltlichen Rahmen der Datenbank an.")
            ui.input(value=topic, label="Thema", placeholder="z. B. Plattformspiele").bind_value_to(self, "topic_input_value")
            ui.textarea(
                value=topic_context,
                label="Zusätzliche Beschreibung (optional)",
                placeholder=("Beschreibe die Welt, den Bereich oder die Perspektive, die gemeint ist, "
                             "sowie wichtige Begriffe und was nicht dazugehören soll."),
                ).classes("w-full").bind_label_to(self, "topic_context_input_value")
            ui.label("Wenn ausgefüllt, hilft die Beschreibung dabei, Tabellen und Begriffe genauer vorzuschlagen.")

            ui.button("Senden", on_click=lambda: self._next_page())


        ui.keyboard(on_key=self._handle_key, ignore=["textarea"])


    def _next_page(self) -> None:
        """Saves topic that user chose and redirects to :class:`db_generation.gen_02_choose_tables_page`"""

        if not str(self._topic_input_value or "").strip():
            with ui.dialog() as dialog, ui.card(), ui.column():
                ui.label("Bitte gib ein Thema für die Datenbank an.")
                ui.button("Ok", on_click=dialog.close)
            dialog.open()
            return

        if sensitive_data.check_sensitive_inputs([
            ("Thema", str(self._topic_input_value or "")),
            ("Zusätzliche Beschreibung", str(self._topic_context_input_value or "")),
        ]):
            return

        self.navigate_to(pages.Pages.CHOOSE_TABLES, prompt=True)


    def _handle_key(self, e: events.KeyEventArguments) -> None:
        if e.action.keydown and e.key.enter:
            self._next_page()


    def __getitem__(self, key: str) -> Any:
        match key:
            case _:
                raise KeyError(f"{key} not found in TokenUsagePage.")


    def __setitem__(self, key: str, value: object) -> None:
        match key:
            case "topic_input_value":
                if value is None:
                    self._topic_input_value = ""
                elif isinstance(value, type(self._topic_input_value)):
                    self._topic_input_value = value
                else:
                    raise(TypeError(f"'{key}' has to be of type '{type(self._topic_input_value)}' but is "
                                    f"'{type(value)}'."))
            case "topic_context_input_value":
                if value is None:
                    self._topic_context_input_value = ""
                elif isinstance(value, type(self._topic_context_input_value)):
                    self._topic_context_input_value = value
                else:
                    raise(TypeError(f"'{key}' has to be of type '{type(self._topic_context_input_value)}'but is "
                                    f"'{type(value)}."))
            case _:
                raise KeyError(f"{key} not found in TokenUsagePage.")


    def __delitem__(self, key: str):
        raise RuntimeError("CoursePage cannot delete items in mapping!")


    def __iter__(self):
        yield "None"


    def __len__(self) -> int:
        return 0
