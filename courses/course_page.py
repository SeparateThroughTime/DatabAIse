"""Module for displaying and managing the courses

.. attention::

    Occasionally the Page gets in an endless reload loop. The cause could be a reload on connection loss
    when the AI takes too long. Further investigation necessary.
"""
import json
import logging
import sqlite3
import warnings
from collections.abc import MutableMapping
from enum import Enum
from sqlite3 import Connection, DatabaseError
from typing import Any, cast, override

import pandas
from nicegui import Client, app, events, ui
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


class CoursePage(pages.Page, MutableMapping[str, object]):
    """Class to build the page"""

    def __init__(self, control_group: bool=False, client: Client | None=None):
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
        self._symbol_controls_id: int
        self._exercise_pointer: int = 1
        self._course_template: CourseTemplate

        # Primary use for nicegui bindings
        self._user_input: str = ""
        self._sql_input_id: int
        self._symbol_visible: bool = False
        self._result_table_visible: bool
        self._result_table_rows: list[dict[str, Any]]
        self._result_table_columns: list[dict[str, Any]]
        self._feedback_label_text: str
        self._error_feedback_label_visible: bool = False
        self._success_feedback_label_visible: bool = False
        self._wrong_feedback_label_visible: bool = False
        self._previous_button_enabled: bool = True
        self._next_button_text: str = "Nächste Aufgabe"

        super().__init__(control_group= control_group, client=client)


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
                ui.button("Kurs neu generieren", on_click=self._regenerate_course)

            with ui.column():
                ui.markdown(self._course_name)
                with pages.SubCard(), ui.column():
                    ui.markdown("Hintergrundgeschichte").classes("text-h5")
                    ui.restructured_text("").bind_content_from(self, "story")


                with pages.SubCard(), ui.column():
                    with ui.row().classes("w-full justify-between items-center"):
                        ui.markdown("Aufgabe").classes("text-h5")
                        saved_symbol_buttons = pages.load_user_storage("symbol_visible", bool, False)
                        ui.switch("Sonderzeichen", value=bool(saved_symbol_buttons), 
                            on_change=self._on_symbol_buttons_change).bind_value_to(self, "symbol_visible")
                    with ui.row():
                        ui.button("Vorherige Aufgabe", on_click=lambda: self._load_exercise(increment=-1)
                                  ).bind_enabled_from(self, "previous_button_enabled")
                        ui.button("Nächste Aufgabe", on_click=lambda: self._load_exercise(increment=1)
                                  ).bind_text_from(self, "next_button_text")
                    ui.pagination(1, len(self._course_template.exercise_solutions), direction_links=False
                                  ).bind_value(self, "exercise_pointer").on("click", self._on_pagination_change)
                    ui.restructured_text("").bind_content_from(self, "exercise")
                    with ui.row().classes("w-full no-wrap gap-2"):
                        sql_input = ui.textarea(on_change=self._on_sql_input_change).classes("grow min-w-0"
                            ).bind_value(self, "sql_input")
                        self._sql_input_id = sql_input.id
                        with ui.grid(columns=2).classes("w-fit shrink-0 gap-1", remove="w-full"
                                                        ) as symbol_controls:
                            symbol_controls.bind_visibility_from(self, "symbol_visible")
                            self._symbol_controls_id = symbol_controls.id
                            for symbol in ["_", ".", "'", ">", "<", "=", "+", "-"]:
                                ui.button(symbol, on_click=lambda event, symbol=symbol: self._insert_sql_symbol(symbol)
                                    ).props(f'dense aria-label="{symbol}"').classes("w-9 min-w-0 p-0")

                    ui.timer(0.1, self._initialize_symbol_buttons, once=True)
                    ui.button("Antwort überprüfen", on_click=self._run_sql)
                    pages.SuccessLabel("").bind_visibility_from(self, "success_feedback_label_visible"
                                         ).bind_text_from(self, "feedback_label_text")
                    pages.ErrorLabel("").bind_visibility_from(self, "error_feedback_label_visible"
                                       ).bind_text_from(self, "feedback_label_text")
                    pages.WrongLabel("").bind_visibility_from(self, "wrong_feedback_label_visible"
                                       ).bind_text_from(self, "feedback_label_text")
                    self._result_table()

                with ui.card(), ui.column():
                    ui.markdown("Tabellen der Datenbank für diesen Kurs").classes("text-h5")
                    with ui.row():
                        db_source = pages.Pages.CREATE_DATABASE if pages.Pages.CREATE_DATABASE in \
                            app.storage.user["database_build"] else pages.Pages.UPLOAD_DATABASE
                        self._course_database_structure = DatabaseStructure3.model_validate(
                            app.storage.user["database_build"][db_source])
                        for table in self._course_database_structure.tables:
                            with ui.expansion(table.name).props('expand-icon-class="text-white"').classes(
                                    'bg-secondary text-white'):
                                ui.table(columns=[{'name': "name", 'label': "Spalte", 'field': "name"},
                                                  {'name': "type", 'label': "Typ", 'field': "type"}],
                                         rows=[{"name": attribute.name, "type": attribute.type}
                                                  for attribute in table.attributes]).classes('bg-secondary text-white')

        if self._course_name in app.storage.user["courses"]:
            self._load_course_safe()
        else:
            ui.timer(0.1, lambda: pages.wait_for_ai_response_dialog(self._generate_course), once=True)
        logger.info("Page built finished.")


    @ui.refreshable_method
    def _result_table(self) -> None:
        try:
            rows = self._result_table_rows
            columns = self._result_table_columns
            visible = self._result_table_visible
        except AttributeError:
            rows: list[dict[str, Any]] = [{}]
            columns: list[dict[str, Any]] = [{}]
            visible = False
        ui.table(rows=rows, columns=columns).set_visibility(visible)
        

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

        correct_query: str = self._sample_solutions.exercise_solutions[self._exercise_pointer - 1].sql_query
        correct_result: DataFrame = pandas.read_sql_query(correct_query, self._database_instance) # pyright: ignore[reportUnknownMemberType]
        if self._user_input == "":
            logger.debug("Method ran with empty user_input and aborts.")
            return

        self._feedback_label_text = ""
        self._error_feedback_label_visible = False
        self._success_feedback_label_visible = False
        self._wrong_feedback_label_visible = False

        try:
            user_result: DataFrame = pandas.read_sql_query(self._user_input, self._database_instance) # pyright: ignore[reportUnknownMemberType]
        except pandas.errors.DatabaseError as e:
            self._feedback_label_text = str(e)
            self._error_feedback_label_visible = True
            self._result_table_visible = False
            self._user_answers[self._exercise_pointer - 1] = (self._user_input, Proofreading.SYNTAX)
        else:
            with warnings.catch_warnings(record=False):
                warnings.simplefilter("ignore")
                self._result_table_rows, self._result_table_columns = self._pandas_df_to_rows_and_columns(user_result)
            if correct_result.equals(user_result):
                self._feedback_label_text = "Deine Antwort ist richtig!"
                self._success_feedback_label_visible = True
                self._user_answers[self._exercise_pointer - 1] = (self._user_input, Proofreading.CORRECT)
            else:
                self._feedback_label_text = ("Dein Ergebnis stimmt noch nicht mit den Lösungen überein.\n"
                                            "Überprüfe, ob du einen Fehler gemacht hast. Falls du trotzdem glaubst, "
                                            "dass deine Eingabe korrekt ist, frage bei deiner Lehrkraft nach. Da "
                                            "die Aufgaben KI-generiert sind, könnte auch die Lösung falsch sein.")
                self._wrong_feedback_label_visible = True
                self._user_answers[self._exercise_pointer - 1] = (self._user_input, Proofreading.WRONG)
            self._result_table_visible = True
        finally:
            self._result_table.refresh()
            app.storage.user["courses"][self._course_name]["user_answers"] = self._user_answers


    def _load_exercise(self, increment: int = 0) -> None:
        """Triggered from the next_button to display next exercise."""

        self._exercise_pointer += increment
        app.storage.user["courses"][self._course_name]["exercise_pointer"] = self._exercise_pointer

        if self._exercise_pointer > len(self._course.exercises):
            self._finished_course()
            return

        if self._exercise_pointer >= len(self._course.exercises):
            self._next_button_text = "Kurs abschließen"
        else:
            self._next_button_text = "Nächste Aufgabe"

        if self._exercise_pointer - 1 <= 0:
            self._previous_button_enabled = False
        else:
            self._previous_button_enabled = True

        if self._exercise_pointer - 1 > len(self._course.exercises):
            return

        self._result_table_visible = False
        self._feedback_label_text = ""
        self._error_feedback_label_visible = False
        self._success_feedback_label_visible = False
        self._wrong_feedback_label_visible = False
        self._user_input = ""

        self._result_table.refresh()

        user_answer = self._user_answers[self._exercise_pointer - 1]
        if user_answer is not None:
            (self._user_input, _) = (self._user_answers[self._exercise_pointer - 1] or ("", None))
            if self._user_input:
                logger.info("Found user answer for exercise.")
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
            self._database_structure, self._course_template)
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
        self._exercise_pointer = 1

        self._ready()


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
            course_data: dict[str, Any] = pages.load_user_storage(
                "courses", dict[str, dict[str, Any]])[self._course_name]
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
            self._user_answers = course_data["user_answers"]
            self._exercise_pointer = course_data["exercise_pointer"]
            self._exercise_pointer = ((self._exercise_pointer - 1) % len(self._course.exercises)) + 1
        except (KeyError, ValueError):
            logger.exception("Error on loading course. Generating new course to proceed.")
            ui.timer(0.1, self._generate_course, once=True)
        else:
            self._exercise_pointer = course_data["exercise_pointer"]
            self._exercise_pointer = ((self._exercise_pointer - 1) % len(self._course.exercises)) + 1
            self._ready()


    def _ready(self) -> None:
        """Run after all data is ready to use.

        As the AI prompts need to run in a different thread than the page
        all variables that depend on the result need to be set outside
        __init__(). So after loading the course safe **or** after the course
        generation this method should run to set those variables.
        """

        app.storage.user["courses"][self._course_name]["user_answers"] = self._user_answers
        self._load_exercise()
        logger.info("UI updated.")


    def _handle_key(self, e: events.KeyEventArguments) -> None:
        if e.action.keydown and e.key.enter:
            self._run_sql()


    async def _initialize_symbol_buttons(self) -> None:
        if "symbol_visible" not in app.storage.user:
            initial_visibility: Any = cast(Any, await ui.run_javascript(f"""(() => {{
                const controls = getHtmlElement({self._symbol_controls_id});
                if (!controls) return null;
                return getComputedStyle(controls).display !== 'none';
            }})()"""))
            if not isinstance(initial_visibility, bool):
                raise RuntimeError("Could not determine SQL symbol button visibility")
            self._symbol_visible = initial_visibility
            app.storage.user["symbol_visible"] = self._symbol_visible
        
        else:
            self._symbol_visible = pages.load_user_storage("symbol_visible", bool, False)


    def _on_symbol_buttons_change(self) -> None:
        app.storage.user["symbol_visible"] = self._symbol_visible


    async def _insert_sql_symbol(self, symbol: str) -> None:
        textarea_id = json.dumps(str(self._sql_input_id))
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
        app.storage.user["courses"][self._course_name]["sql_input_value"] = self._user_input
        user_answer = self._user_answers[self._exercise_pointer - 1]
        if user_answer is not None and user_answer != Proofreading.NO_PROOFREADING:
            return
        self._user_answers[self._exercise_pointer - 1] = (self._user_input, Proofreading.NO_PROOFREADING)
        app.storage.user["courses"][self._course_name]["user_answers"] = self._user_answers


    def _on_pagination_change(self) -> None:
        logger.debug("Pagination click detected")
        print(f"pointer: {self._exercise_pointer}")
        self._load_exercise()


    def __getitem__(self, key: str) -> Any:
        match key:
            case "story":
                try:
                    return self._course.story
                except AttributeError:
                    return ""
            case "exercise":
                try:
                    return self._course.exercises[self._exercise_pointer - 1]
                except AttributeError:
                    return ""
                except IndexError:
                    return ""
            case "sql_input":
                return self._user_input
            case "symbol_visible":
                return self._symbol_visible
            case "feedback_label_text":
                return self._feedback_label_text
            case "error_feedback_label_visible":
                return self._error_feedback_label_visible
            case "success_feedback_label_visible":
                return self._success_feedback_label_visible
            case "wrong_feedback_label_visible":
                return self._wrong_feedback_label_visible
            case "exercise_pointer":
                return self._exercise_pointer
            case "previous_button_enabled":
                return self._previous_button_enabled
            case "next_button_text":
                return self._next_button_text
            case _:
                raise KeyError(f"{key} not found in TokenUsagePage.")


    def __setitem__(self, key: str, value: object) -> None:
        match key:
            case "sql_input":
                if isinstance(value, type(self._user_input)):
                    self._user_input = value
                else:
                    raise(TypeError(f"'{key}' has to be of type '{type(self._user_input)}'."))
            case "symbol_visible":
                if isinstance(value, type(self._symbol_visible)):
                    self._symbol_visible = value
                else:
                    raise(TypeError(f"'{key}' has to be of type '{type(self._symbol_visible)}'."))
            case "exercise_pointer":
                if isinstance(value, type(self._exercise_pointer)):
                    self._exercise_pointer = value
                else:
                    raise(TypeError(f"'{key}' has to be of type '{type(self._exercise_pointer)}'."))
            case _:
                raise KeyError(f"{key} not found in TokenUsagePage.")


    def __delitem__(self, key: str):
        raise RuntimeError("CoursePage cannot delete items in mapping!")


    def __iter__(self):
        yield "story"
        yield "exercise"
        yield "sql_input"
        yield "symbol_visible"
        yield "feedback_label_text"
        yield "error_feedback_label_visible"
        yield "success_feedback_label_visible"
        yield "wrong_feedback_label_visible"
        yield "exercise_pointer"
        yield "previous_button_enabled"
        yield "next_button_text"


    def __len__(self) -> int:
        return 11
