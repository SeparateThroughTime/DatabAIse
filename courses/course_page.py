"""Module for displaying and managing the courses

.. attention::

    Occasionally the Page gets in an endless reload loop. The cause could be a reload on connection loss
    when the AI takes too long. Further investigation necessary.
"""
import json
import logging
import sqlite3
import warnings
from enum import Enum
from sqlite3 import Connection, DatabaseError
from typing import Any, cast, override

import pandas
from nicegui import Client, app, events, ui
from nicegui.elements.button import Button
from nicegui.elements.grid import Grid
from nicegui.elements.label import Label
from nicegui.elements.markdown import Markdown
from nicegui.elements.pagination import Pagination
from nicegui.elements.restructured_text import ReStructuredText
from nicegui.elements.switch import Switch
from nicegui.elements.table import Table
from nicegui.elements.textarea import Textarea
from pandas.core.frame import DataFrame

import databaise
import logger_module
import pages
from base_models import Course, CourseTemplate, DatabaseStructure3

logger: logging.Logger = logger_module.create_logger("course_page")


class Proofreading(Enum):
    NO_PROOFREADING = 0
    CORRECT = 1
    WRONG = 2
    SYNTAX = 3


class CoursePage(pages.Page):
    """Class to build the page"""

    def __init__(self, control_group: bool=False, client: Client | None=None):
        super().__init__(control_group= control_group, client=client)
        self._database_instance: Connection

        self._sql_string: str
        self._database_structure: DatabaseStructure3
        self._course_database_structure: DatabaseStructure3 | None
        self._course_table_names: list[str]
        self._course_number: int
        self._course: Course
        self._sample_solutions: CourseTemplate
        self._course_name: str
        self._user_answers: list[tuple[str, Proofreading] | None]
        self._exercise_pointer: int
        self._course_template: CourseTemplate

        self._choose_course_button: Button
        self._regenerate_button: Button
        self._topic_markdown: Markdown
        self._story_textfield: ReStructuredText
        self._exercise_textfield: ReStructuredText
        self._sql_input: Textarea
        self._symbol_controls: Grid
        self._symbol_buttons_switch: Switch
        self._run_button: Button
        self._result_table: Table
        self._error_feedback_label: Label
        self._success_feedback_label: Label
        self._wrong_feedback_label: Label
        self._pagination: Pagination
        self._previous_button: Button
        self._next_button: Button

    def _nav_list_setter(self, val: None):
        self._nav_list = [pages.Pages.HOME, pages.Pages.CHOOSE_COURSE, pages.Pages.COURSE]


    @override
    def save_progress(self):
        # The progress is saved dynamically whenever any value is changed.
        pass


    @override
    def get_page(self):
        logger.info("Start loading page.")
        self._course_name = pages.load_user_storage("course_name", str)
        self._sql_string = pages.load_user_storage("sql_string", str)
        database_build: dict[str, Any] = pages.load_user_storage("database_build", dict[str, Any])
        self._database_structure = DatabaseStructure3.model_validate(database_build[pages.Pages.CREATE_DATABASE]) \
            if pages.Pages.CREATE_DATABASE in database_build \
            else DatabaseStructure3.model_validate(database_build[pages.Pages.UPLOAD_DATABASE])
        self._course_template \
            = CourseTemplate.model_validate_json(pages.load_user_storage("course_template", str))
        self._course_number = pages.load_user_storage(
            "course_number",
            int,
            int(self._course_name.split(":", maxsplit=1)[0].split()[-1]),
        )
        saved_course = app.storage.user["courses"].get(self._course_name, {})
        self._course_table_names = saved_course.get("table_names", [])
        try:
            self._course_database_structure = (
                databaise.course_database_subset(
                    self._database_structure,
                    self._course_table_names,
                    self._course_number,
                )
                if self._course_table_names
                else None
            )
        except ValueError:
            logger.info("Saved course table selection is outdated; generating a new course.")
            self._course_table_names = []
            self._course_database_structure = None
            app.storage.user["courses"].pop(self._course_name, None)

        self._database_instance = databaise.create_virtual_database(
            self._sql_string,
            set(self._course_table_names) if self._course_table_names else None,
        )

        ui.keyboard(on_key=self._handle_key)
        with pages.MainCard():

            with ui.column().classes("items-start", remove="items-center"), ui.row().classes("justify-between"):
                self._regenerate_button = ui.button("Kurs neu generieren", on_click=self._regenerate_course)

            with ui.column():
                self._topic_markdown = ui.markdown(self._course_name)
                with pages.SubCard(), ui.column():
                    ui.markdown("Hintergrundgeschichte").classes("text-h5")
                    self._story_textfield = ui.restructured_text("")


                with pages.SubCard(), ui.column():
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.markdown("Aufgabe").classes("text-h5")
                        saved_symbol_buttons = pages.load_user_storage("sql_symbol_buttons_enabled", bool, False)
                        self._symbol_buttons_switch = ui.switch(
                            "Sonderzeichen",
                            value=bool(saved_symbol_buttons),
                            on_change=self._on_symbol_buttons_change,
                        )
                    with ui.row():
                        self._previous_button = ui.button("Vorherige Aufgabe",
                                                on_click=lambda: self._load_exercise(self._exercise_pointer - 1))
                        self._next_button = ui.button("Nächste Aufgabe",
                                                on_click=lambda: self._load_exercise(self._exercise_pointer + 1))
                    self._pagination = ui.pagination(1, len(self._course_template.exercise_solutions),
                                                        direction_links=False)
                    self._pagination.on("click", self._on_pagination_change)
                    self._exercise_textfield = ui.restructured_text("")
                    with ui.row().classes("w-full no-wrap gap-2"):
                        self._sql_input = ui.textarea(on_change=self._on_sql_input_change).classes("grow min-w-0")
                        self._symbol_controls = ui.grid(columns=2).classes(
                            "lt-lg w-fit shrink-0 gap-1", remove="w-full")
                        with self._symbol_controls:
                            for symbol in ["_", ".", "'", ">", "<", "=", "+", "-"]:
                                ui.button(symbol, on_click=lambda event, symbol=symbol: self._insert_sql_symbol(symbol)) \
                                    .props(f'dense aria-label="{symbol}"') \
                                    .classes("w-9 min-w-0 p-0")
                    ui.timer(0.1, self._initialize_symbol_buttons, once=True)
                    self._run_button = ui.button("Antwort überprüfen", on_click=self._run_sql)
                    self._success_feedback_label = pages.SuccessLabel("").set_visibility(False)
                    self._error_feedback_label = pages.ErrorLabel("").set_visibility(False)
                    self._wrong_feedback_label = pages.WrongLabel("").set_visibility(False)
                    self._result_table = ui.table(rows=[{}], columns=[{}])
                    self._result_table.set_visibility(False)

                self._render_course_tables()

        if self._course_name in app.storage.user["courses"]:
            self._load_course_safe()
        else:
            ui.timer(0.1, lambda: pages.wait_for_ai_response_dialog(self._generate_course), once=True)
        logger.info("Page built finished.")


    def _finished_course(self) -> None:
        """Triggered from the next_button after the last exercise to return to ChooseCoursePage."""

        self.navigate_to(pages.Pages.CHOOSE_COURSE)


    @staticmethod
    def _pandas_df_to_rows_and_columns(df: DataFrame) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """Method copied and edited from nicegui.elements.table.

        If the change will be included to nicegui, this will be deprecated."""

        import itertools

        import pandas as pd  # pylint: disable=import-outside-toplevel

        if isinstance(df.columns, pd.MultiIndex):
            raise TypeError('MultiIndex columns are not supported. '
                             'You can convert them to strings using something like '
                             '`df.columns = ["_".join(col) for col in df.columns.values]`.')

        def is_special_dtype(dtype: Any):
            return (pd.api.types.is_datetime64_any_dtype(dtype) or
                    pd.api.types.is_timedelta64_dtype(dtype) or
                    pd.api.types.is_complex_dtype(dtype) or
                    pd.api.types.is_object_dtype(dtype) or
                    isinstance(dtype, (pd.PeriodDtype, pd.IntervalDtype)))
        special_cols = df.columns[df.dtypes.apply(is_special_dtype)]

        duplicate_columns: list[bool] = df.columns.duplicated(False).tolist()

        # Any condition where df will be changed
        if (not special_cols.empty or any(duplicate_columns) or
                not isinstance(df.index, pd.RangeIndex) or df.index.name is not None):
            df = df.copy()

        if not isinstance(df.index, pd.RangeIndex) or df.index.name is not None:
            df = df.reset_index()
            duplicate_columns = df.columns.duplicated(False).tolist()

        col_labels = df.columns.copy()
        if any(duplicate_columns):
            new_col_names: list[str] = []
            duplicate_counter: int = 0
            for col, is_duplicate in itertools.zip_longest(df.columns, duplicate_columns):
                column_suffix: str = ''
                if is_duplicate:
                    column_suffix = f'_{duplicate_counter}'
                    duplicate_counter += 1
                new_col_names.append(f'{col}{column_suffix}')
            df.columns = new_col_names
            duplicate_labels = sorted({label for label, is_dup in zip(col_labels, duplicate_columns)
                                       if is_dup})
            logger.warning(f'The pandas DataFrame has duplicate column names ({duplicate_labels}). '
                      f'The row fields are numbered to keep them unique, while the column labels stay unchanged.')

            # special_cols need update due to changes
            special_cols = df.columns[df.dtypes.apply(is_special_dtype)]

        if not special_cols.empty:
            df[special_cols] = df[special_cols].astype(str)

        rows = [{name: val for name, val in itertools.zip_longest(df.columns, row)}
                for row in df.itertuples(index=False)]
        cols = [{'name': name, 'label': label, 'field': name}
                for name, label in itertools.zip_longest(df.columns, col_labels)]
        return rows, cols


    def _run_sql(self) -> None:
        """Triggered from the run_button to run sql query.

        User query is executed on database. If it runs an error the error will
        be shown to the user. If the execution succeeds, the result will be
        compared to the result of the sample solution and the user gets a
        feedback whether there answer is correct.
        """

        correct_query: str = self._sample_solutions.exercise_solutions[self._exercise_pointer].sql_query
        correct_result: DataFrame = pandas.read_sql_query(correct_query, self._database_instance) # pyright: ignore[reportUnknownMemberType]
        user_input = self._sql_input.value or ""
        if user_input == "":
            logger.debug("Method ran with empty user_input and aborts.")
            return

        self._error_feedback_label.text = ""
        self._error_feedback_label.set_visibility(False)
        self._success_feedback_label.text = ""
        self._success_feedback_label.set_visibility(False)
        self._wrong_feedback_label.text = ""
        self._wrong_feedback_label.set_visibility(False)

        try:
            user_result: DataFrame = pandas.read_sql_query(user_input, self._database_instance) # pyright: ignore[reportUnknownMemberType]
        except pandas.errors.DatabaseError as e:
            self._error_feedback_label.text = str(e)
            self._error_feedback_label.set_visibility(True)
            self._result_table.set_visibility(False)
            self._user_answers[self._exercise_pointer] = (user_input, Proofreading.SYNTAX)
        else:
            with warnings.catch_warnings(record=False):
                warnings.simplefilter("ignore")
                self._result_table.rows, self._result_table.columns = self._pandas_df_to_rows_and_columns(user_result)
            if correct_result.equals(user_result):
                self._success_feedback_label.text = "Deine Antwort ist richtig!"
                self._success_feedback_label.set_visibility(True)
                self._user_answers[self._exercise_pointer] = (user_input, Proofreading.CORRECT)
            else:
                self._wrong_feedback_label.text = ("Dein Ergebnis stimmt noch nicht mit den Lösungen überein.\n"
                                            "Überprüfe, ob du einen Fehler gemacht hast. Falls du trotzdem glaubst, "
                                            "dass deine Eingabe korrekt ist, frage bei deiner Lehrkraft nach. Da "
                                            "die Aufgaben KI-generiert sind, könnte auch die Lösung falsch sein.")
                self._wrong_feedback_label.set_visibility(True)
                self._user_answers[self._exercise_pointer] = (user_input, Proofreading.WRONG)
            self._result_table.set_visibility(True)
        finally:
            app.storage.user["courses"][self._course_name]["user_answers"] = self._user_answers


    def _load_exercise(self, exercise_pointer: int) -> None:
        """Triggered from the next_button to display next exercise."""

        self._exercise_pointer = exercise_pointer
        app.storage.user["courses"][self._course_name]["exercise_pointer"] = self._exercise_pointer
        self._pagination.set_value(self._exercise_pointer + 1)

        if self._exercise_pointer > len(self._course.exercises):
            self._finished_course()
            return

        if self._exercise_pointer + 1> len(self._course.exercises):
            self._next_button.text = "Kurs abschließen"
        else:
            self._next_button.text = "Nächste Aufgabe"

        if self._exercise_pointer <= 0:
            self._previous_button.props("disabled")
        else:
            self._previous_button.props(remove="disabled")

        if self._exercise_pointer > len(self._course.exercises):
            #raise Exception("Exercise " + str(exercise_pointer) + " does not exist in:\n" + str(app.storage.user["exercise_json"]))
            return

        self._result_table.set_visibility(False)
        self._error_feedback_label.text = ""
        self._error_feedback_label.set_visibility(False)
        self._success_feedback_label.text = ""
        self._success_feedback_label.set_visibility(False)
        self._wrong_feedback_label.text = ""
        self._wrong_feedback_label.set_visibility(False)
        self._exercise_textfield.content = self._course.exercises[self._exercise_pointer]
        self._sql_input.value = ""

        user_answer = self._user_answers[self._exercise_pointer]
        if user_answer is not None:
            (user_input, _) = (self._user_answers[self._exercise_pointer] or (None, None))
            if user_input is not None:
                logger.info("Found user answer for exercise.")
                self._sql_input.value = user_input
                self._run_sql()


    async def _generate_course(self) -> None:
        """Start prompt and update page afterward."""

        table_selection = await databaise.course_select_tables(
            self._database_structure,
            self._course_template,
            self._course_number,
        )
        self._course_table_names = table_selection.table_names
        self._course_database_structure = databaise.course_database_subset(
            self._database_structure,
            self._course_table_names,
            self._course_number,
        )
        self._database_instance.close()
        self._database_instance = databaise.create_virtual_database(
            self._sql_string,
            set(self._course_table_names),
        )
        self._render_course_tables.refresh()
        app.storage.user["courses"][self._course_name] = {
            "table_names": self._course_table_names,
        }
        assert self._course_database_structure is not None
        logger.info("Start AI call for sample solutions.")
        self._sample_solutions = await databaise.course_create_sample_solutions(
            self._course_database_structure,
            self._course_template,
        )
        logger.info("Sample solutions generated.")
        app.storage.user["courses"][self._course_name]["sample_solutions"] = self._sample_solutions.model_dump_json()
        logger.info("Start AI call for course generation.")
        self._course = await databaise.course_create_exercise(
            self._sample_solutions,
            self._course_database_structure,
        )
        logger.info("Course generated.")
        app.storage.user["courses"][self._course_name]["course"] = self._course.model_dump_json()
        self._user_answers = [None for _ in self._course.exercises]

        self._ready(0)


    @ui.refreshable_method
    def _render_course_tables(self) -> None:
        with ui.card(), ui.column():
            ui.markdown("Tabellen für diesen Kurs").classes("text-h5")
            if self._course_database_structure is None:
                ui.label("Die passenden Tabellen werden ausgewählt.")
                return

            with ui.row():
                for table in self._course_database_structure.tables:
                    with ui.expansion(table.name).props('expand-icon-class="text-white"').classes(
                            'bg-secondary text-white'):
                        ui.table(columns=[{'name': "name", 'label': "Spalte", 'field': "name"},
                                          {'name': "type", 'label': "Typ", 'field': "type"}],
                                 rows=[{"name": attribute.name, "type": attribute.type}
                                       for attribute in table.attributes]).classes('bg-secondary text-white')


    def _regenerate_course(self) -> None:
        with ui.dialog() as dialog, ui.card(), ui.column():
            ui.markdown("Kurs neu generieren?")
            ui.restructured_text("Durch das Neugenerieren des Kurses, gehen alle bisherigen Antworten verloren."
                                 " Der Kurs wird auf Basis der aktuellen Datenbank nochmals von der KI generiert.")
            with ui.row():
                ui.button("Neu generieren!",
                          on_click=lambda: (ui.timer(0.1,
                                                     lambda: pages.wait_for_ai_response_dialog(self._generate_course),
                                                     once=True), dialog.close()))
                ui.button("Abbrechen", on_click=lambda: dialog.close)
        dialog.open()


    def _load_course_safe(self) -> None:
        """Load course safe."""

        try:
            course_data: dict[str, Any] = pages.load_user_storage("courses", dict[str, dict[str, Any]])[self._course_name]
            self._course_table_names = course_data["table_names"]
            self._course_database_structure = databaise.course_database_subset(
                self._database_structure,
                self._course_table_names,
                self._course_number,
            )
            self._database_instance.close()
            self._database_instance = databaise.create_virtual_database(
                self._sql_string,
                set(self._course_table_names),
            )
            self._render_course_tables.refresh()
            self._sample_solutions = CourseTemplate.model_validate_json(course_data["sample_solutions"])
            self._course = Course.model_validate_json(course_data["course"])
            self._story_textfield.content = self._course.story
            self._user_answers = course_data["user_answers"]
            self._exercise_pointer = course_data["exercise_pointer"]
            self._exercise_pointer = ((self._exercise_pointer - 1) % len(self._course.exercises)) + 1
        except (KeyError, ValueError):
            logger.exception("Error on loading course. Generating new course to proceed.")
            ui.timer(0.1, self._generate_course, once=True)
        else:
            self._ready(course_data["exercise_pointer"])


    def _ready(self, exercise_pointer: int) -> None:
        """Run after all data is ready to use.

        As the AI prompts need to run in a different thread than the page
        all variables that depend on the result need to be set outside
        __init__(). So after loading the course safe **or** after the course
        generation this method should run to set those variables.
        """

        app.storage.user["courses"][self._course_name]["user_answers"] = self._user_answers
        self._story_textfield.content = self._course.story
        self._load_exercise(exercise_pointer)
        logger.info("UI updated.")


    def _handle_key(self, e: events.KeyEventArguments) -> None:
        if e.action.keydown and e.key.enter:
            self._run_sql()


    async def _initialize_symbol_buttons(self) -> None:
        if "sql_symbol_buttons_enabled" not in app.storage.user:
            controls_id = json.dumps(str(self._symbol_controls.id))
            initial_visibility: Any = cast(Any, await ui.run_javascript(f"""(() => {{
                const controls = getHtmlElement({controls_id});
                if (!controls) return null;
                return getComputedStyle(controls).display !== 'none';
            }})()"""))
            if not isinstance(initial_visibility, bool):
                raise RuntimeError("Could not determine SQL symbol button visibility")
            enabled = initial_visibility
            app.storage.user["sql_symbol_buttons_enabled"] = enabled
        
        else:
            enabled = pages.load_user_storage("sql_symbol_buttons_enabled", bool, False)

        self._symbol_controls.classes(remove="lt-lg")
        self._symbol_controls.set_visibility(enabled)
        self._symbol_buttons_switch.value = enabled


    def _on_symbol_buttons_change(self, event: events.ValueChangeEventArguments[bool | None]) -> None:
        enabled = bool(event.value)
        app.storage.user["sql_symbol_buttons_enabled"] = enabled
        self._symbol_controls.set_visibility(enabled)


    async def _insert_sql_symbol(self, symbol: str) -> None:
        textarea_id = json.dumps(str(self._sql_input.id))
        inserted: Any = cast(Any, await ui.run_javascript(f"""(() => {{
            const field = getHtmlElement({textarea_id});
            const textarea = field?.querySelector('textarea');
            if (!textarea) return false;
            const start = textarea.selectionStart;
            const end = textarea.selectionEnd;
            textarea.setRangeText({json.dumps(symbol)}, start, end, 'end');
            textarea.dispatchEvent(new Event('input', {{bubbles: true}}));
            textarea.focus();
            return true;
        }})()"""))
        if inserted is not True:
            raise RuntimeError("Could not insert SQL symbol into the answer field")


    def _on_sql_input_change(self) -> None:
        sql_input_value = self._sql_input.value or ""
        app.storage.user["courses"][self._course_name]["sql_input_value"] = sql_input_value
        user_answer = self._user_answers[self._exercise_pointer]
        if user_answer is not None and user_answer != Proofreading.NO_PROOFREADING:
            return
        self._user_answers[self._exercise_pointer] = (sql_input_value, Proofreading.NO_PROOFREADING)
        app.storage.user["courses"][self._course_name]["user_answers"] = self._user_answers


    def _on_pagination_change(self) -> None:
        logger.debug("Pagination click detected")
        pagination_value = (self._pagination.value or 0) - 1
        self._load_exercise(pagination_value)
