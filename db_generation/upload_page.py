"""Module for page where user can upload a database."""

from typing import TypedDict, override

from nicegui import Client, app, events, ui
from nicegui.elements.upload_files import FileUpload

import pages
from data_conversion import database_structure
from logger_module import DatabAIseLogger

logger = DatabAIseLogger(__name__)


class UploadPage(pages.Page):

    def __init__(self, control_group: bool = False, client: Client | None = None):
        self._ui_data_bus = TypedDict("ChooseTopicPageDict", {
            "err_label_text": str,
            "err_label_visible": bool,
            "course_button_enabled": bool,
        })(
            err_label_text="Keine Datei ausgewählt!",
            err_label_visible=False,
            course_button_enabled=False,
        )

        super().__init__(control_group=control_group, client=client)


    def _nav_list_setter(self, val: None):
        self._nav_list = [pages.Pages.HOME, pages.Pages.UPLOAD_DATABASE]

    @override
    def get_page(self) -> None:
        """Function to build the page"""

        with pages.MainCard(), ui.column():
            ui.markdown("Datenbank hochladen")
            ui.restructured_text(
                "Hier kannst du deine bereits erstellte Datenbank hochladen. Bitte beachte, dass nur Datenbanken " \
                "funktionieren, die mit diesem Tool erstellt wurden.")
            ui.upload(label="SQL-File", max_file_size=512288, on_upload=lambda e: self._on_upload(e.file),
                      auto_upload=True, on_rejected=self._on_rejected).props('accept=".sql"')
            pages.ErrorLabel("Keine Datei ausgewählt!").bind_text_from(self, "err_label_text"
                                                      ).bind_visibility_from(self, "err_label_visible")
            ui.button("Zur Kurswahl", on_click=self._next_page).bind_enabled_from(self, "course_button_enabled")
            ui.keyboard(on_key=self._handle_key)

    @override
    def save_progress(self):
        pass

    def _handle_key(self, e: events.KeyEventArguments) -> None:
        if e.action.keydown and e.key.enter:
            self._next_page()

    def _next_page(self) -> None:
        """Redirects to :class:`courses.choos_course_page` if upload was successful."""

        if "sql_string" not in app.storage.user:
            self["err_lable_text"] = "Keine Datei ausgewählt!"
            self["err_label_visible"] = True
            return

        self.navigate_to(pages.Pages.CHOOSE_COURSE)

    async def _on_upload(self, sql_file: FileUpload) -> None:
        """Safes uploaded file in user storage."""

        sql_string = await sql_file.text()
        app.storage.user["sql_string"] = sql_string
        database = database_structure.sql_to_db_structure_3(
            sql_string, disable_debug=False)
        app.storage.user["database_build"] = {
            pages.Pages.UPLOAD_DATABASE: database.model_dump()}
        print(database.model_dump_json(indent=2))
        app.storage.user["courses"] = {}
        self["course_button_enabled"] = True
        self["err_label_visible"] = False

    # noinspection unused-parameter

    def _on_rejected(self) -> None:
        """Notify user for file rejection"""

        self["err_label_text"] = "Fehler beim Upload. Eventuell is die Datei zu groß oder der Dateityp falsch.",
        self["err_label_visible"] = True
