"""Module for Page where user can choose a topic."""
from collections.abc import MutableMapping
from typing import Any, override

from nicegui import Client, app, events, ui

import pages


class ChooseTopicPage(pages.Page, MutableMapping[str, Any]):

    def __init__(self, control_group: bool = False, client: Client | None = None):
        self._topic_input_value: str = ""

        super().__init__(control_group=control_group, client=client)


    def _nav_list_setter(self, val: None):
        self._nav_list = pages.generate_dynamic_db_generation_nav_list(pages.Pages.CHOOSE_TOPIC)


    @override
    def save_progress(self):
        app.storage.user["database_build"][pages.Pages.CHOOSE_TOPIC] = self._topic_input_value


    @override
    def get_page(self) -> None:
        """Function to build the page"""

        if not "database_build" in app.storage.user or self.prompt:
            app.storage.user["database_build"] = {}

        topic: str | None = None
        if pages.Pages.CHOOSE_TOPIC in app.storage.user["database_build"]:
            topic = pages.load_user_storage("database_build", dict[str, Any])[pages.Pages.CHOOSE_TOPIC]

        with pages.MainCard(), ui.column():
            ui.markdown("Thema der Datenbank")
            ui.label("Gib zuerst das Thema der Datenbank an.")

            with ui.row():
                ui.label("Thema:")
                ui.input(value=topic, placeholder="Thema der Datenbank").bind_value_to(self, "topic_input_value")

            ui.button("Senden", on_click=lambda: self._next_page())


        ui.keyboard(on_key=self._handle_key, ignore=[])


    def _next_page(self) -> None:
        """Saves topic that user chose and redirects to :class:`db_generation.gen_02_choose_tables_page`"""

        self.navigate_to(pages.Pages.CHOOSE_TABLES, prompt=True)


    def _handle_key(self, e: events.KeyEventArguments) -> None:
        if e.action.keydown and e.key.enter:
            self._next_page()


    def __getitem__(self, key: str) -> Any:
        match key:
            case _:
                raise KeyError(f"{key} not found in ChooseTopicPage.")


    def __setitem__(self, key: str, value: object) -> None:
        match key:
            case "topic_input_value":
                if isinstance(value, type(self._topic_input_value)):
                    self._topic_input_value = value
                else:
                    raise(TypeError(f"'{key}' has to be of type '{type(self._topic_input_value)}'."))
            case _:
                raise KeyError(f"{key} not found in ChooseTopicPage.")


    def __delitem__(self, key: str):
        raise RuntimeError("ChooseTopicPage cannot delete items in mapping!")


    def __iter__(self):
        yield "None"


    def __len__(self) -> int:
        return 0
