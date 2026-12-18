"""Module for page where user can choose attributes"""
import re
from typing import cast, overload, override

from nicegui import app, events, ui
from nicegui.elements.input import Input

import databaise
import pages
import sensitive_data
from base_models import DatabaseStructure0, DatabaseStructure1, Table1
from logger_module import DatabAIseLogger

logger = DatabAIseLogger(__name__)


class ChooseAttributesPage(pages.Page):

    _pre_database_build: DatabaseStructure0
    _post_database_build: DatabaseStructure1
    _table_uis: list["ChooseAttributesPage.TableUI"]
    _generated_attributes: list[list[str]]
    _user_edited_attributes: dict[tuple[int, int], str]

    def _nav_list_setter(self, val: None):
        self._nav_list = pages.generate_dynamic_db_generation_nav_list(
            pages.Pages.CHOOSE_ATTRIBUTES)

    @override
    def save_progress(self):
        app.storage.user["database_build"][pages.Pages.CHOOSE_ATTRIBUTES] = self._post_database_build.model_dump()

    @override
    def get_page(self, control_group: bool = False) -> None:
        """Function to build the page"""

        self._pre_database_build = DatabaseStructure0.model_validate(
            app.storage.user["database_build"][pages.Pages.CHOOSE_TABLES])
        self._table_uis = []
        topic = self._pre_database_build.topic
        tables = self._pre_database_build.tables

        if pages.Pages.CHOOSE_ATTRIBUTES in app.storage.user["database_build"] and not self.prompt:
            self._post_database_build = DatabaseStructure1.model_validate(
                app.storage.user["database_build"][pages.Pages.CHOOSE_ATTRIBUTES])
            topic = self._post_database_build.topic
            tables = self._post_database_build.tables
        self._generated_attributes = [
            list(table.attributes) if isinstance(table, Table1) else []
            for table in tables
        ]
        self._user_edited_attributes = {}

        with pages.MainCard():
            with ui.column().classes("items-start", remove="items-center"), ui.row().classes("justify-between"):
                ui.button("Attribute neu generieren", on_click=lambda: pages.wait_for_ai_response_dialog(
                    self._start_prompt))
            with ui.column():
                ui.markdown(f"Attribute der Tabellen für die Datenbank {topic}")
                ui.restructured_text("Überprüfe, ob die Attribute für die Tabellen sinnvoll sind. "
                                    "Du kannst sie auch noch anpassen vor dem nächsten Schritt.")

                with ui.grid(columns=3):
                    for table, table_number in zip(tables, range(len(tables))):
                        self._table_uis.append(
                            ChooseAttributesPage.TableUI(self, table_number, table))

                ui.button("Senden", on_click=lambda: self._next_page())
        ui.keyboard(on_key=self._handle_key, ignore=[])
        if self.prompt:
            ui.timer(0.1, lambda: pages.wait_for_ai_response_dialog(
                self._start_prompt), once=True)

    async def _start_prompt(self) -> None:
        self._post_database_build = await databaise.db_create_attributes(self._pre_database_build)
        self._generated_attributes = [list(table.attributes) for table in self._post_database_build.tables]
        self._user_edited_attributes.clear()
        for table_ui, table in zip(self._table_uis, self._post_database_build.tables):
            table_ui.table_attributes = table.attributes
            table_ui.refresh()
        self.save_progress()
        self.prompt = False
        

    class TableUI:
        _choose_attribute_page: "ChooseAttributesPage"
        table_number: int
        table_name: str
        table_attributes: list[str]

        @overload
        def __init__(self, choose_attribute_page: "ChooseAttributesPage", table_number: int, table: Table1) -> None:
            pass

        @overload
        def __init__(self, choose_attribute_page: "ChooseAttributesPage", table_number: int, table: str) -> None:
            pass

        def __init__(self, choose_attribute_page, table_number, table):
            self._choose_attribute_page = choose_attribute_page
            self.table_number = table_number
            if isinstance(table, str):
                self.table_name = table
                self.table_attributes = []
            elif isinstance(table, Table1):
                self.table_name = table.name
                self.table_attributes = table.attributes
            else:
                raise TypeError(
                    f"table needs to be str or _Table1 but is {type(cast(object, table))}.")
            self._table_ui()

        def refresh(self) -> None:
            self._table_ui.refresh()

        @ui.refreshable_method
        def _table_ui(self) -> None:
            with pages.MiniCard(), ui.column():
                ui.label(self.table_name)
                for attribute_counter, attribute in enumerate(self.table_attributes):
                    with ui.row():
                        attribute_input: Input = ui.input(
                            f"Attribut {attribute_counter + 1}")
                        attribute_input.value = attribute
                        attribute_input.on("change", lambda e, i=attribute_counter:
                                           self._choose_attribute_page._on_input_value_change(self.table_number, i, e.args))
                        remove_button = ui.button(
                            icon="delete").props("color=negative")
                        remove_button.on("click", lambda event, i=attribute_counter:
                                         self._choose_attribute_page._on_remove_button_click(self.table_number, i))
                add_button = ui.button(icon="add").props(
                    "color=positive").classes("w-full")
                add_button.on("click", lambda: self._choose_attribute_page._on_add_button_click(
                    self.table_number))

    def _on_add_button_click(self, table_number: int) -> None:
        self._post_database_build.tables[table_number].attributes.append("")
        self._generated_attributes[table_number].append("")
        self._table_uis[table_number].refresh()

    def _on_remove_button_click(self, table_number: int, attribute_number: int) -> None:
        self._post_database_build.tables[table_number].attributes.pop(
            attribute_number)
        self._generated_attributes[table_number].pop(attribute_number)
        self._user_edited_attributes = {
            (edited_table, edited_attribute - 1 if edited_table == table_number and edited_attribute > attribute_number
             else edited_attribute): value
            for (edited_table, edited_attribute), value in self._user_edited_attributes.items()
            if (edited_table, edited_attribute) != (table_number, attribute_number)
        }
        self._table_uis[table_number].refresh()

    def _handle_key(self, e: events.KeyEventArguments) -> None:
        if e.action.keydown and e.key.enter:
            self._next_page()

    def _on_input_value_change(self, table_number: int, attribute_number: int, value: str) -> None:
        self._post_database_build.tables[table_number].attributes[attribute_number] = value
        generated_value = self._generated_attributes[table_number][attribute_number]
        key = (table_number, attribute_number)
        if value == generated_value:
            self._user_edited_attributes.pop(key, None)
        else:
            self._user_edited_attributes[key] = value

    def _next_page(self) -> None:
        """Saves attributes and redirects to :class:`db_generation.gen_04_create_database_page`"""

        if sensitive_data.check_sensitive_inputs([
            (f"Attribut {attribute_number + 1} in Tabelle {table_number + 1}", value)
            for (table_number, attribute_number), value in self._user_edited_attributes.items()
        ]):
            return

        if any(len(table.attributes) < 1 for table in self._post_database_build.tables):
            with ui.dialog() as dialog, ui.card(), ui.column():
                ui.label("In einer oder mehrerer Tabellen sind keine Attribute vorhanden. Bitte füge in allen Tabelle "
                         "Attribute hinzu und versuche es erneut. "
                         "Alternativ kannst du auch diese Seite neu laden, damit erneut Attributsnamen generiert werden.")
                ui.button("Ok", on_click=dialog.close)
            dialog.open()
            return

        if any(any(re.sub("[_]", "", databaise.namingConventions(attribute)) == ""
                   for attribute in table.attributes) for table in self._post_database_build.tables):
            with ui.dialog() as dialog, ui.card(), ui.column():
                ui.label("Ein oder mehrere Attribute haben keinen gültigen Namen. Bitte überprüfe die Attributsnamen "
                         "und versuche es erneut.")
                ui.button("Ok", on_click=dialog.close)
            dialog.open()
            return

        self.navigate_to(pages.Pages.CREATE_DATABASE, prompt=True)

    async def _on_regenerate_button_click(self):
        await self._start_prompt()
