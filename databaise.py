"""Main Module for DatabAIse

Run this to start the Server.
Here is a collection of basic functions, that are used throughout the project.
These are for prompting and for conversion of sql and json formats.
The functions for prompting use strings excessively.
This is because the AI APIs use strings as inputs and return strings.
Probably a conversion is necessary after using them.
"""
import os
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import cast, overload

import pandas
from agents import Agent, ModelSettings, Runner, RunResult, Usage
from nicegui import ui
from openai.types import Reasoning

import pages
from base_models import (
    MIN_ENTITY_TABLE_ROWS,
    MIN_JUNCTION_TABLE_ROWS,
    ORPHANED_MAX,
    ORPHANED_MIN,
    TOTAL_DATA_ENTRIES,
    UNREFERENCED_MIN,
    UNREFERRED_MAX,
    Course,
    CourseTableSelection,
    CourseTemplate,
    DatabaseStructure0,
    DatabaseStructure1,
    DatabaseStructure2,
    DatabaseStructure3,
    DatabaseTableClassification,
    Table3,
)
from course_template_schema import (
    is_domain_date_attribute,
    is_domain_numeric_measure,
    is_domain_text_attribute,
)
from data_conversion import database_structure
from logger_module import DatabAIseLogger

MAX_TABLES: int = 8
MAX_ATTRIBUTES: int = 5
_TABLE_GENERATION_ATTEMPTS = 3

_COMPLEX_MODEL = "gpt-6-luna"
_STRUCTURED_MODEL = "gpt-5.4-mini"
_SIMPLE_MODEL = "gpt-6-luna"

logger = DatabAIseLogger(__name__)


async def _run_agent(agent: Agent[object], prompt: str) -> RunResult:
    """Run an agent and persist its aggregate token usage."""

    result = await Runner.run(agent, prompt)
    _record_token_usage(agent.name, str(agent.model), result.context_wrapper.usage)
    return result


def create_virtual_database(
    sql_string: str,
    included_table_names: set[str] | None = None,
) -> sqlite3.Connection:
    logger.debug(f"Creating virtual database with SQL file:\n{sql_string}")
    database_instance = sqlite3.connect(":memory:")
    sql_errors: list[tuple[str, sqlite3.DatabaseError]] = []
    for query in sql_string.splitlines()[2:]:
        try:
            database_instance.execute(query)
        except sqlite3.DatabaseError as e:
            # raising error here would lead to error on page loading. Sql errors are mostly due to an error of
            # AI content. The error is raised later, so the user will get a notification but can proceed if possible.
            sql_errors.append((query, e))
    database_instance.commit()
    logger.info("Virtual database connected.")

    if sql_errors:
        with ui.dialog() as dialog, ui.card(), ui.column():
            ui.markdown("Fehler beim Laden der Datenbank")
            ui.restructured_text("Ein oder mehrere Fehler sind beim Ausführen der SQL-Datei aufgetreten. "
                                    "Vermutlich liegt dies an einem Fehler der KI während dem Erstellen der "
                                    "Datenbank. "
                                    "Die könnte sich auf die Funktionsweise des Kurses auswirken. "
                                    "Falls es zu schwerwiegenden Problemen kommt, muss eine neue Datenbank generiert "
                                    "werden.\n\n"
                                    "Fehler:")
            for query, error in sql_errors:
                pages.ErrorLabel(f"Query: '{query}'\nError: '{error}'")
            ui.button("Ok :(", on_click=dialog.close)
        dialog.open()

    if included_table_names is not None:
        available_table_names = {
            row[0] for row in database_instance.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        missing_table_names = included_table_names - available_table_names
        if missing_table_names:
            database_instance.close()
            raise ValueError(f"Selected tables do not exist in the SQL database: {sorted(missing_table_names)}")
        for table_name in available_table_names - included_table_names:
            escaped_table_name = table_name.replace('"', '""')
            database_instance.execute(f'DROP TABLE "{escaped_table_name}"')
        database_instance.commit()

    return database_instance


def _record_token_usage(
    agent_name: str,
    model_name: str,
    usage: Usage,
    db_path: str | Path = "token_tracker.db",
) -> None:
    """Persist aggregate token usage for one completed agent run."""

    connection = sqlite3.connect(db_path)
    try:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS ai_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent_name TEXT NOT NULL,
                    model TEXT NOT NULL,
                    input_tokens INTEGER NOT NULL,
                    output_tokens INTEGER NOT NULL,
                    total_tokens INTEGER NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(ai_calls)")
            }
            if "model" not in columns:
                connection.execute(
                    "ALTER TABLE ai_calls ADD COLUMN model TEXT NOT NULL DEFAULT ''"
                )
            connection.execute(
                """
                INSERT INTO ai_calls (
                    agent_name, model, input_tokens, output_tokens, total_tokens, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    agent_name,
                    model_name,
                    usage.input_tokens,
                    usage.output_tokens,
                    usage.total_tokens,
                    datetime.now(UTC).isoformat(),
                ),
            )
    finally:
        connection.close()

_course_select_tables_agent = Agent(
    name="course table selector",
    instructions="""Select the database tables that should be visible and usable in one SQL course.
                 Return only exact table names from the supplied database, without duplicates.
                 Select exactly the requested number of tables. Courses 1 to 4 teach projection, filtering,
                 sorting, and aggregation using one table per query; include multiple suitable tables so exercises
                 can vary their subject and data. Course 1 needs a table with at least five attributes; course 2
                 needs text and numeric attributes; course 3 needs text, numeric, and date-like attributes; course 4
                 needs a numeric measure and a useful grouping attribute. Include at least one table that supports
                 the full course template, and prefer other tables that offer distinct useful data.
                 Course 5 teaches joins; include a junction table and both entity tables it connects, then use
                 remaining selections to provide additional useful relationships and exercise variety. Include a
                 self-referencing entity if one is available. Course 6 uses the entire database: select every table.
                 Do not select tables requiring an unselected table to complete a chosen relationship.
                 Use the supplied course number, abstract exercise template, schema, and data to make the choice.
                 Return no explanation.""",
    model=_STRUCTURED_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="medium"
        )
    ),
    output_type=CourseTableSelection
)


def _course_table_count(course_number: int, database: DatabaseStructure3) -> int:
    if course_number not in range(1, 7):
        raise ValueError(f"Expected course_number between 1 and 6, got {course_number}.")
    if not database.tables:
        raise ValueError("Cannot select course tables from an empty database.")
    if course_number == 5 and len(database.tables) < 3:
        raise ValueError("Course 5 requires at least three database tables.")
    requested_count = {
        1: 2,
        2: 3,
        3: 4,
        4: 5,
        5: 6,
        6: len(database.tables),
    }[course_number]
    return min(requested_count, len(database.tables))


def _course_table_has_capabilities(table: Table3, course_number: int) -> bool:
    text_attributes = [
        attribute for attribute in table.attributes
        if is_domain_text_attribute(attribute)
    ]
    numeric_measures = [
        attribute for attribute in table.attributes
        if is_domain_numeric_measure(attribute)
    ]
    integer_measures = [
        attribute for attribute in numeric_measures
        if attribute.type.value == "INT"
    ]
    decimal_measures = [
        attribute for attribute in numeric_measures
        if attribute.type.value == "DEC"
    ]
    date_attributes = [
        attribute for attribute in table.attributes
        if is_domain_date_attribute(attribute)
    ]

    if course_number == 1:
        return (
            len(table.attributes) >= 5
            and len(text_attributes) >= 2
            and len(numeric_measures) >= 2
        )
    if course_number == 2:
        return (
            len(table.attributes) >= 4
            and len(text_attributes) >= 2
            and bool(numeric_measures)
        )
    if course_number == 3:
        return (
            len(text_attributes) >= 2
            and len(integer_measures) >= 3
            and len(decimal_measures) >= 1
            and bool(date_attributes)
        )
    if course_number == 4:
        return (
            len(table.attributes) >= 3
            and len(numeric_measures) >= 1
            and len(text_attributes) >= 1
        )
    return False


def course_database_subset(
    database: DatabaseStructure3,
    table_names: list[str],
    course_number: int,
) -> DatabaseStructure3:
    """Return a validated course schema without relationships to hidden tables."""

    expected_count = _course_table_count(course_number, database)
    if len(table_names) != expected_count or len(set(table_names)) != len(table_names):
        raise ValueError(f"Course {course_number} requires {expected_count} unique tables; got {table_names}.")

    tables_by_name = {table.name: table for table in database.tables}
    unknown_table_names = set(table_names) - tables_by_name.keys()
    if unknown_table_names:
        raise ValueError(f"Selected tables are not in the database: {sorted(unknown_table_names)}")

    selected_names = set(table_names)
    selected_tables = [tables_by_name[name] for name in table_names]

    if course_number <= 4 and not any(
        _course_table_has_capabilities(table, course_number)
        for table in selected_tables
    ):
        raise ValueError(f"At least one selected table must support the varied exercises in course {course_number}.")

    if course_number == 5:
        _, junction_tables = database.split_entity_junction_tables()
        junction_names = {table.name for table in junction_tables}
        selected_junctions = [table for table in selected_tables if table.name in junction_names]
        selected_entity_names = selected_names - junction_names
        if not any(
            len({
                attribute.foreign_ref_table_name
                for attribute in table.attributes
                if attribute.foreign_key and attribute.foreign_ref_table_name in selected_entity_names
            }) >= 2
            for table in selected_junctions
        ):
            raise ValueError("Course 5 requires a selected junction table and both of its entity tables.")
        if not any(
            any(is_domain_numeric_measure(attribute) for attribute in table.attributes)
            for table in selected_tables
        ):
            raise ValueError("Course 5 requires at least one non-key domain numeric measure.")
        if not any(
            any(is_domain_text_attribute(attribute) for attribute in table.attributes)
            for table in selected_tables
        ):
            raise ValueError("Course 5 requires at least one non-key text or categorical attribute.")
        recursive_relationships = [
            attribute
            for table in selected_tables
            for attribute in table.attributes
            if attribute.foreign_key
            and attribute.foreign_ref_table_name == table.name
        ]
        if not recursive_relationships:
            raise ValueError("Course 5 requires a selected recursive relationship.")

    if course_number == 6:
        relationship_count = sum(
            1
            for table in selected_tables
            for attribute in table.attributes
            if attribute.foreign_key
        )
        measure_count = sum(
            1
            for table in selected_tables
            for attribute in table.attributes
            if is_domain_numeric_measure(attribute)
        )
        if relationship_count < 2:
            raise ValueError("Course 6 requires at least two relationship keys for correlated subqueries.")
        if measure_count < 2:
            raise ValueError("Course 6 requires at least two non-key domain numeric measures.")

    filtered_tables: list[Table3] = []
    for table in selected_tables:
        attributes = [
            attribute.model_copy(update={
                "foreign_key": False,
                "foreign_ref_table_name": None,
                "foreign_ref_attribute_name": None,
            })
            if attribute.foreign_key and attribute.foreign_ref_table_name not in selected_names
            else attribute.model_copy()
            for attribute in table.attributes
        ]
        filtered_tables.append(table.model_copy(update={"attributes": attributes}))

    return DatabaseStructure3.model_construct(
        topic=database.topic,
        tables=filtered_tables,
    )


async def course_select_tables(
    database: DatabaseStructure3,
    course_template: CourseTemplate,
    course_number: int,
) -> CourseTableSelection:
    """Choose and validate a progressively larger set of course tables."""

    selection: CourseTableSelection
    if course_number == 6:
        selection = CourseTableSelection(table_names=[table.name for table in database.tables])
    else:
        table_count = _course_table_count(course_number, database)
        result = await _run_agent(
            _course_select_tables_agent,
            f"Select exactly {table_count} tables for course {course_number}.\n"
            f"Course exercise template: {course_template.model_dump_json()}\n"
            f"Database: {database.model_dump_json()}",
        )
        selection = result.final_output
    course_database_subset(database, selection.table_names, course_number)
    return selection


_course_create_sample_solutions_agent = Agent(
    name="sample solution generator",
    instructions="""Create concrete SQL sample solutions for the provided database.
                 Use only the tables, attributes, values, and relationships in the supplied database.
                 Interpret their names according to the supplied topic and schema. Never introduce an
                 attribute or relationship that is absent from the schema.
                 Replace every instruction in square brackets with a valid table name, attribute name, output
                 expression, condition, or SQL clause from the supplied database. Do not invent tables or
                 attributes, add unrelated query features, or change the abstract query's intent.
                 Resolve literal placeholders separately from schema identifiers: [Varchar], [Int], [Int1]-[Int3],
                 [DEC], and [Nachkommastellen] must become representative values from the supplied data and its
                 types, while [Zahlenspalte], [Gruppenspalte], [Textspalte], and [Spalte...] must become real
                 schema attributes. Never use a primary key or foreign key as an arithmetic operand, numeric filter,
                 SUM/AVG/MIN/MAX operand, sorting measure, or aggregate measure unless the template operation is
                 explicitly a key count or join/correlation. Prefer attributes marked domain_measure.
                 If the schema has no eligible domain measure or relationship for the abstract operation, stop
                 rather than substituting an ID or weakening the query concept.
                 Preserve every exercise's 'text' value and the original order of 'exercise_solutions'.
                 When replacing a join template that contains exactly two tables, join entity tables only:
                 never use a relation table or junction table as either of the two joined tables. Use a relation
                 table only when the abstract template explicitly requires a path that connects two entity tables
                 through it, resulting in two joins and three table references. For recursive joins, the two
                 table references may be two aliases of the same entity table.
                 Treat the complete solution sequence as a whole and make adjacent exercises clearly distinct.
                 Before selecting concrete names for a query, compare it with the previous and next solutions.
                 Avoid two neighboring queries that use the same FROM/JOIN backbone and differ only by one selected
                 attribute or one output alias. When a template would otherwise create this near-duplicate, vary
                 the chosen tables or attributes, add or replace a meaningful WHERE, ORDER BY, GROUP BY, DISTINCT,
                 JOIN type, or aggregation, or use a different join relationship, provided the abstract template
                 remains unchanged. Never sacrifice the template's query concept for this variety.
                 Generate only valid SQL for the supplied schema. Check the supplied data before writing filtering,
                 orphaned-record, or unreferenced-record queries: each query must produce at least one row, and
                 every query with ordering must produce at least three rows.
                 Do not make a query with equivalent result to a reduced query by omitting a required condition or attribute.
                 Return no prose or explanation.""",
    model=_COMPLEX_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="high"
        )
    ),
    output_type=CourseTemplate
)
"""Agent for generating sample solutions."""


async def course_create_sample_solutions(database: DatabaseStructure3, course_template: CourseTemplate) -> CourseTemplate:
    """Generates SQL statements with a given database and course template.

    :param database: Database with data.
    :param course_template:
        Abstract course template. See :doc:`/templates/course_templates` for
        more information.
    :return: Sample solutions for the course.
    """

    abstract_template = course_template.model_dump_json()
    measure_operations = (
        "Zahlenspalte",
        "IntSpalte",
        "FloatSpalte",
        "SUM(",
        "AVG(",
        "MIN(",
        "MAX(",
        "ROUND(",
        "+",
        "*",
    )
    has_measure_operation = any(operation in abstract_template for operation in measure_operations)
    has_domain_measure = any(
        is_domain_numeric_measure(attribute)
        for table in database.tables
        for attribute in table.attributes
    )
    if has_measure_operation and not has_domain_measure:
        raise ValueError(
            "The database cannot support this course template because it has no non-key "
            "domain numeric measure."
        )

    relationship_operations = ("Fremdschluessel", "Primaerschluessel", "JOIN", "Relationstabelle")
    has_relationship_operation = any(operation in abstract_template for operation in relationship_operations)
    has_relationship = any(
        attribute.foreign_key
        for table in database.tables
        for attribute in table.attributes
    )
    if has_relationship_operation and not has_relationship:
        raise ValueError(
            "The database cannot support this course template because it has no foreign-key "
            "relationships."
        )

    result = await _run_agent(_course_create_sample_solutions_agent,
                              f"Generate sample solutions for database: {database.model_dump_json()} with the "
                              f"abstract SQL queries: {course_template.model_dump_json()}.")
    sample_solutions: CourseTemplate = result.final_output
    logger.debug(f"_course_create_sample_solutions_agent produced:\n{result.final_output.model_dump_json(indent=2)}")
    await test_sample_solutions(sample_solutions, database)
    return result.final_output


def _domain_measure_usage_errors(
    sql_query: str,
    database: DatabaseStructure3,
) -> list[str]:
    attributes = {
        attribute.name: attribute
        for table in database.tables
        for attribute in table.attributes
    }
    errors: list[str] = []

    aggregate_pattern = re.compile(
        r"\b(SUM|AVG|MIN|MAX|ROUND)\s*\(([^)]*)\)",
        flags=re.IGNORECASE,
    )
    for match in aggregate_pattern.finditer(sql_query):
        expression = match.group(2)
        for name in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", expression):
            attribute = attributes.get(name)
            if attribute is not None and not is_domain_numeric_measure(attribute):
                errors.append(
                    f"{match.group(1)} uses non-domain attribute {attribute.name!r}"
                )

    arithmetic_pattern = re.compile(
        r"\b[A-Za-z_][A-Za-z0-9_.]*\b\s*[+\-*]\s*"
        r"(?:\b[A-Za-z_][A-Za-z0-9_.]*\b|\b\d+(?:\.\d+)?\b)",
        flags=re.IGNORECASE,
    )
    for match in arithmetic_pattern.finditer(sql_query):
        for name in re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*\b", match.group(0)):
            attribute = attributes.get(name)
            if attribute is not None and not is_domain_numeric_measure(attribute):
                errors.append(
                    f"Arithmetic uses non-domain attribute {attribute.name!r}"
                )

    return list(dict.fromkeys(errors))


_course_repair_exercise_agent = Agent(
    name="query repair",
    instructions="""You get a database and a list of sql queries with the errors when running them. Fix each query with
                    as few changes as possible.""",
    model=_SIMPLE_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="none"
        )
    ),
    output_type=list[str]
)

_course_repair_exercise_result_agent = Agent(
    name="query result repair",
    instructions="""You get a database and a list of sql queries with empty results. Fix each query with
                    as few changes as possible so that it returns at least one entry. For queries containing
                    ORDER BY, require at least three returned rows.""",
    model=_SIMPLE_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="none"
        )
    ),
    output_type=list[str]
)


async def test_sample_solutions(sample_solutions: CourseTemplate, database: DatabaseStructure3) -> None:
    sql_string = database_structure.db_structure_3_to_sql(database)
    database_instance = create_virtual_database(sql_string)

    unresolved_placeholders = [
        (index, re.findall(r"\[[^\[\]]+\]", exercise_solution.sql_query))
        for index, exercise_solution in enumerate(sample_solutions.exercise_solutions)
        if re.search(r"\[[^\[\]]+\]", exercise_solution.sql_query)
    ]
    if unresolved_placeholders:
        raise RuntimeError(
            f"Exercise solutions contain unresolved bracket placeholders: {unresolved_placeholders}"
        )

    faulty_queries: list[tuple[int, str, str | None]]
    max_attempts = 3
    for attempts in range(max_attempts + 1):
        faulty_queries = []
        for index, exercise_solution in enumerate(sample_solutions.exercise_solutions):
            try:
                pandas.read_sql_query(exercise_solution.sql_query, database_instance) # pyright: ignore[reportUnknownMemberType]
            except pandas.errors.DatabaseError as e:
                faulty_queries.append((index, exercise_solution.sql_query, str(e)))

        if not faulty_queries:
            break
        if attempts >= max_attempts:
            raise RuntimeError(f"Exercise repair agent still produced queries that result in errors after "
                               f"{max_attempts} attempts.")

        repaired_queries = (await _run_agent(_course_repair_exercise_agent,
                                f"database: {database.model_dump_json()}\n"
                                f"queries with errors: "
                                f"{[f'{query}: {error}' for _, query, error in faulty_queries]}")).final_output
        assert len(faulty_queries) == len(repaired_queries)
        for (index, _, _), repaired_query in zip(faulty_queries, repaired_queries):
            sample_solutions.exercise_solutions[index].sql_query = repaired_query

    measure_usage_errors = [
        (index, errors)
        for index, exercise_solution in enumerate(sample_solutions.exercise_solutions)
        if (errors := _domain_measure_usage_errors(exercise_solution.sql_query, database))
    ]
    if measure_usage_errors:
        raise RuntimeError(
            f"Exercise solutions use keys or non-domain fields for arithmetic or aggregates: "
            f"{measure_usage_errors}"
        )

    for attempts in range(max_attempts + 1):
        faulty_queries = []
        for index, exercise_solution in enumerate(sample_solutions.exercise_solutions):
            result = pandas.read_sql_query(exercise_solution.sql_query, database_instance) # pyright: ignore[reportUnknownMemberType]
            is_ordered = bool(re.search(r"\bORDER\s+BY\b", exercise_solution.sql_query, flags=re.IGNORECASE))
            if result.empty or (is_ordered and len(result) < 3):
                faulty_queries.append((index, exercise_solution.sql_query, None))

        if not faulty_queries:
            break
        if attempts >= max_attempts:
            raise RuntimeError(f"Exercise result repair agent still produced queries with empty results after "
                               f"{max_attempts} attempts.")
        
        repaired_queries = (await _run_agent(_course_repair_exercise_result_agent,
                                        f"database: {database.model_dump_json()}\n"
                                        f"queries: {[f'{query}' for _, query, _ in faulty_queries]}")).final_output
        assert len(faulty_queries) == len(repaired_queries)
        for (index, _, _), repaired_query in zip(faulty_queries, repaired_queries):
            sample_solutions.exercise_solutions[index].sql_query = repaired_query




_course_create_story_agent = Agent(
    name="story generator",
    instructions="""Write a motivating learning scenario for the supplied database topic.
                 Use only the topic and schema that are present in the input.
                 Return exactly one coherent German story of 50 to 100 words.
                 Do not mention SQL, list technical schema names, add a title, or add commentary.""",
    model=_SIMPLE_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="none"
        )
    ),
    output_type=str
)


_course_create_exercise_agent = Agent(
    name="exercise generator",
    instructions="""Generate one German SQL exercise for each concrete solution, preserving the solution order.
                 Use the exact table and attribute names from the supplied database schema and concrete SQL.
                 Do not invent attributes or facts that are absent from them.
                 The 'story' is background context only; use it for motivation and never repeat it wholesale.
                 Compare neighboring exercises as a sequence and give adjacent tasks visibly different learning
                 goals. Do not present a follow-up task as merely selecting or replacing one column unless the
                 concrete SQL structure is also meaningfully different. Vary the task's framing, requested result,
                 and motivating situation; only vary names or labels when the SQL concept itself requires it.
                 For 'text=false', give a precise technical task that names the required tables and attributes.
                 For 'text=true', describe the task in ordinary language without explicit table or attribute names and give
                 a realistic reason for the requested data. The underlying SQL solution must remain possible.
                 If a SELECT expression uses AS, require the exact alias as the result heading and never confuse
                 aliases with source attributes or table aliases.
                 Put every table name, attribute name, and required output column name in single quotation marks.
                 Generate only 'story' and 'exercises'; do not return solutions or explanations.""",
    model=_COMPLEX_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="medium"
        )
    ),
    output_type=Course
)
"""Agent to generate exercises based on SQL queries."""

async def course_create_exercise(sample_solutions: CourseTemplate, database: DatabaseStructure3) -> Course:
    """Generates exercises with sample solutions.

    :param sample_solutions: Concrete sample solutions for the course.
    :param database: Database structure.
    :return: Course with underlying story and exercises.
    """


    story = await _run_agent(
        _course_create_story_agent,
        f"Database: {database.model_dump_json()}",
    )
    logger.debug(f"_course_create_story_agent produced:\n{story.final_output}")
    result = await _run_agent(
        _course_create_exercise_agent,
        f"Database: {database.model_dump_json()}\n"
        f"story: '{story.final_output}'; SQL queries: '{sample_solutions.model_dump_json()}';",
    )
    logger.debug(f"_course_create_exercise_agent produced:\n{result.final_output.model_dump_json(indent=2)}")
    return result.final_output


_db_create_tables_agent = Agent(
    name="table generator",
    instructions="""Generate the smallest coherent set of domain entity tables that supports varied SQL exercises.
                 Treat the requested maximum as a strict ceiling, not a target. Prefer a compact schema, usually
                 three to five entities, and use fewer when they adequately cover the topic and exercises.
                 Add more only when distinct, topic-relevant entities are genuinely needed.
                 Ensure the entities can support three meaningful 1-to-many and two many-to-many relationship.
                 Across the entity set, retain enough domain entities to cover all course templates: one-table
                 projection/filter/sort/aggregate exercises, direct 1-to-many joins, two many-to-many junction,
                 recursive joins, scalar and correlated subqueries, and derived-table subqueries.
                 Do not make relationship or numeric columns stand in for topic entities or domain measures.
                 Do not invent extra entities merely to create more relationships or to fill the table limit.
                 This step generates domain entities only. The many-to-many relationships are conceptual
                 requirements; they will be implemented as relationship tables in a later step. Never include
                 junction, bridge, link, association, or other relationship tables in this output.
                 The supplied topic is domain guidance, not an exhaustive entity list or a hard limit on schema
                 structure. Use topic-specific entities and terminology wherever sensible; prefer
                 their domain-specific names over generic substitutes.
                 When the topic does not provide enough entities for the required relations, add a small
                 number of relevant supporting entities. Choose entities that fit the topic instead of unrelated
                 generic filler. If the topic is empty or ambiguous, build a practical schema from the
                 information available rather than stopping or omitting needed structures.
                 Prioritize the minimum table and relation coverage needed for the exercises, then specialize that
                 structure using the supplied topic. Do not generate logging, audit, or implementation-only tables.
                 Use unique, SQL-friendly German table names or established German loanwords.
                 Preserve the supplied topic in the 'topic' field and return no explanation.""",
    model=_STRUCTURED_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="medium"
        )
    ),
    output_type=DatabaseStructure0
)
"""Agent for generating table names.

The agent generates a compact set of entities; relationships are added later.
"""

_db_classify_tables_agent = Agent(
    name="table type validator",
    instructions="""Classify every supplied table name for the stated topic.
                 An entity table represents a domain object or concept with its own identity.
                 A relationship table exists only to connect instances of two or more other entities, such as a
                 junction, bridge, link, or association table. Do not classify a table as a relationship table
                 merely because it has a compound name or might later contain foreign keys.
                 Put every supplied table name in exactly one list and preserve its spelling exactly.
                 Return no prose.""",
    model=_STRUCTURED_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="medium"
        )
    ),
    output_type=DatabaseTableClassification
)


def _relationship_tables(
    generated_tables: DatabaseStructure0,
    classification: DatabaseTableClassification,
) -> list[str]:
    entity_tables = classification.entity_tables
    relationship_tables = classification.relationship_tables
    classified_tables = entity_tables + relationship_tables

    if (
        len(classified_tables) != len(set(classified_tables))
        or set(classified_tables) != set(generated_tables.tables)
    ):
        raise ValueError(
            "Table type validator must classify every generated table exactly once. "
            f"Generated: {generated_tables.tables}; classified: {classified_tables}"
        )

    return relationship_tables


async def db_create_tables(
    topic: str,
    max_tables: int = MAX_TABLES,
) -> DatabaseStructure0:
    """Generates tables to a given topic.

    :param topic: Topic for the database.
    :param max_tables: Amount of tables to be generated.
    :return: Generated Tables
    """

    if max_tables < 1:
        raise ValueError(f"max_tables must be at least 1, got {max_tables}.")

    generation_prompt = (
        f"Generate up to {max_tables} domain entity tables for the topic '{topic}'."
    )
    rejection_feedback = ""

    for attempt in range(_TABLE_GENERATION_ATTEMPTS):
        retry_guidance = f"\nRevise the previous proposal: {rejection_feedback}" if rejection_feedback else ""
        result = await _run_agent(_db_create_tables_agent, generation_prompt + retry_guidance)
        candidate = result.final_output
        if not candidate.tables:
            rejection_feedback = "the proposal was empty; return the smallest useful non-empty entity schema."
            logger.warning("Rejected table proposal: %s", rejection_feedback)
            continue
        if len(candidate.tables) > max_tables:
            rejection_feedback = (
                f"it contained {len(candidate.tables)} entity tables, exceeding the hard limit of {max_tables}. "
                "Remove the least necessary entities; do not replace them with filler."
            )
            logger.warning("Rejected table proposal: %s", rejection_feedback)
            continue

        classification = await _run_agent(
            _db_classify_tables_agent,
            f"Topic: {topic}\n"
            f"Classify these generated tables:\n{candidate.model_dump_json()}",
        )
        rejected_tables = _relationship_tables(candidate, classification.final_output)

        if not rejected_tables:
            logger.debug(f"_db_create_tables_agent produced:\n{candidate.model_dump_json(indent=2)}")
            return candidate

        rejection_feedback = (
            "these names represent relationship/junction tables: "
            f"{rejected_tables}. Replace them with genuine domain entities; return entity tables only."
        )
        logger.warning(
            "Rejected relationship tables from table generator (attempt %s/%s): %s",
            attempt + 1,
            _TABLE_GENERATION_ATTEMPTS,
            rejected_tables,
        )

    raise ValueError(
        "Table generation failed validation after "
        f"{_TABLE_GENERATION_ATTEMPTS} attempts. Last rejection: {rejection_feedback}"
    )



# TODO: Check if conditions are fulfilled.
# TODO: Compare conditions with exercises and add missing conditions.
_db_create_attributes_agent = Agent(
    name="attribute generator",
    instructions="""Generate the smallest useful set of meaningful, non-key attributes for the supplied entities.
                 Treat the requested maximum as a strict per-table ceiling, never as a target. Do not fill the
                 available slots by default.
                 Treat the supplied topic and schema as domain guidance, not as a complete attribute list or a hard
                 limit. Add an attribute only when it represents useful, distinct domain data or is needed for
                 course coverage.
                 Preserve topic and table names exactly and use one and only one 'Table1' entry per supplied table.
                 Never suggest primary, foreign, secondary, or other relation columns; primary keys are added later.
                 Across the schema, generate coverage for every course template, not just a single course:
                 include at least two meaningful text attributes, at least three distinct integer measures,
                 at least one DEC measure, and at least one date/time attribute. Include at least two text attributes
                 and two numeric measures on one suitable entity when the maximum permits them; its later primary key
                 gives the five columns needed for projection exercises.
                 Distribution across tables is allowed, but every numeric exercise candidate must be a meaningful
                 domain quantity (for example price, duration, score, quantity, or population), never an ID or code.
                 Include distinct sorting fields, grouping/categorical fields, and filter fields rather than
                 duplicating or inventing redundant attributes.
                 If the maximum is below the required role count for a table, respect it and add as many useful fields
                 as fit; place remaining required coverage on other suitable entities.
                 Other entities usually need only one to three distinct data attributes. Do not duplicate type
                 coverage on every table or add redundant attributes to exhaust the maximum.
                 Output only attribute names, in German or as established loanwords, using lowercase SQL-style names
                 with underscores instead of spaces. Return no types or explanations.""",
    model=_STRUCTURED_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="medium"
        )
    ),
    output_type=DatabaseStructure1
)
"""Agent for generating attributes, used in :func:'db_create_attributes'

The agent generates only non-key attributes and uses the per-table maximum as a ceiling.
"""


_ATTRIBUTE_GENERATION_ATTEMPTS = 3


def _attribute_generation_error(
    source: DatabaseStructure0,
    generated: DatabaseStructure1,
    max_attributes: int,
) -> str | None:
    expected_table_names = source.tables
    generated_table_names = [table.name for table in generated.tables]
    if generated.topic != source.topic or generated_table_names != expected_table_names:
        return (
            "the topic and table names must be preserved exactly and in the supplied order "
            f"(expected {source.topic!r} with {expected_table_names}, got "
            f"{generated.topic!r} with {generated_table_names})"
        )

    over_limit = {
        table.name: len(table.attributes)
        for table in generated.tables
        if len(table.attributes) > max_attributes
    }
    if over_limit:
        return (
            f"these tables exceed the limit of {max_attributes} non-key attributes: {over_limit}. "
            "Remove the least useful or redundant attributes."
        )

    empty_tables = [table.name for table in generated.tables if not table.attributes]
    if empty_tables:
        return f"every entity needs at least one useful attribute; empty tables: {empty_tables}"

    return None


async def db_create_attributes(
    database: DatabaseStructure0,
    max_attributes: int = MAX_ATTRIBUTES,
) -> DatabaseStructure1:
    """Generates attributes for each of a collection of tables for a given topic.

    :param database: Database including topic and table names.
    :param max_attributes: Maximum number of non-key attributes per table.
    :return: Database with generated attributes.
    """

    if max_attributes < 1:
        raise ValueError(f"max_attributes must be at least 1, got {max_attributes}.")

    input_string = (
        f"Generate useful non-key attributes, up to {max_attributes} per table, for:\n"
        f"{database.model_dump_json()}"
    )
    rejection_feedback = ""
    for attempt in range(_ATTRIBUTE_GENERATION_ATTEMPTS):
        retry_guidance = f"\nRevise the previous proposal: {rejection_feedback}" if rejection_feedback else ""
        result = await _run_agent(_db_create_attributes_agent, input_string + retry_guidance)
        candidate = result.final_output
        rejection_feedback = _attribute_generation_error(database, candidate, max_attributes)
        if rejection_feedback is None:
            logger.debug(f"_db_create_attributes_agent produced:\n{candidate.model_dump_json(indent=2)}")
            return candidate

        logger.warning(
            "Rejected attribute proposal (attempt %s/%s): %s",
            attempt + 1,
            _ATTRIBUTE_GENERATION_ATTEMPTS,
            rejection_feedback,
        )

    raise ValueError(
        "Attribute generation failed validation after "
        f"{_ATTRIBUTE_GENERATION_ATTEMPTS} attempts. Last rejection: {rejection_feedback}"
    )


_db_create_attribute_types_agent = Agent(
    name="attribute type generator",
    instructions="""Assign one appropriate type to every existing attribute and preserve topic, table names,
                 attribute names, primary-key flags, and foreign-key flags exactly.
                 Use only VARCHAR, TEXT, BOOL, INT, DEC, DATE, DATETIME, TIME, or YEAR.
                 Assign semantic_role to every attribute: domain_measure for meaningful numeric quantities,
                 text or category for text/categorical fields, date for date/time fields, and other for remaining
                 domain attributes. Never assign domain_measure to an ID, primary key, foreign key, or arbitrary code.
                 Ensure enough role coverage across the schema: at least two text/category attributes, three
                 non-key INT measures, one non-key DEC measure, and one date/time attribute. Use YEAR only when it
                 is genuinely a domain year or age-like measure, not as a substitute for an identifier.
                 Set x and y only for DEC where x is total digits and y is decimal places; otherwise set them to null.
                 Suitable lengths are required for VARCHAR: set x to the intended character length and y to null.
                 Do not add or remove tables or attributes. Return no prose.""",
    model=_SIMPLE_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="none"
        )
    ),
    output_type=DatabaseStructure2
)
"""Agent for generating attribute types, used in :func:`db_finalize_structure`."""

_db_create_primary_keys_agent = Agent(
    name="primary key generator",
    instructions="""Add exactly one primary key to every supplied table and preserve all existing structure.
                 Use an incremental integer ID name in German or as an established loanword, such as
                 '<entity>_id'. Set primary_key=true and semantic_role='other' for the new key.
                 Keep every existing primary_key false and preserve every existing semantic_role.
                 Do not add foreign-key flags or relation references. Do not rename or remove existing attributes.
                 Return no prose.""",
    model=_SIMPLE_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="none"
        )
    ),
    output_type=DatabaseStructure2
)
"""Agent for generating primary keys, used in :func:`db_finalize_structure`."""

_db_create_relations_agent = Agent(
    name="relation generator",
    instructions="""Complete the supplied schema with sensible referential relationships.
                 Use domain-specific names for relationships when possible, and add the relationships needed for
                 exercise coverage.
                 Preserve every topic, table, attribute, type, and existing primary key exactly.
                 Preserve existing semantic_role values. Set semantic_role='other' on every newly added foreign key.
                 Implement at least three 1-to-many relations, three many-to-many relations, and two recursive
                 relations. Implement 1-to-many links as foreign-key attributes on the dependent table.
                 Implement many-to-many links only with new relation tables containing exactly two foreign-key,
                 composite-primary-key attributes of type INT. Add no entity tables.
                 Every foreign-key reference must name an existing table and its existing primary-key attribute.
                 Recursive relations must reference the same table and use distinct source and target attribute names.
                 Use German names or established loanwords and return no prose.""",
    model=_COMPLEX_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="high"
        )
    ),
    output_type=DatabaseStructure2
)
"""Agent for generating relations, used in :func:`db_finalize_structure`.

The agent is instructed to generate at least three 1-to-many, three many-to-many,
and two recursive relations.
"""

async def db_finalize_structure(database: DatabaseStructure1) -> DatabaseStructure2:
    """Generates relations and keys for a given database.

    :param database: database with topic and tables including their attributes.
    :return: Database in json format
    """

    result = await _run_agent(_db_create_attribute_types_agent,database.model_dump_json())
    logger.debug(f"_db_create_attribute_types_agent produced:\n{result.final_output.model_dump_json(indent=2)}")
    result = await _run_agent(_db_create_primary_keys_agent, result.final_output.model_dump_json())
    logger.debug(f"_db_create_primary_keys_agent produced:\n{result.final_output.model_dump_json(indent=2)}")
    result = await _run_agent(_db_create_relations_agent, result.final_output.model_dump_json())
    logger.debug(f"_db_create_relations_agent produced:\n{result.final_output.model_dump_json(indent=2)}")
    return result.final_output


_db_fill_agent = Agent(
    name="database filler",
    instructions=f"""Fill every existing table with authentic, internally consistent German data.
                 Use the supplied topic and schema as domain guidance. Generate varied, plausible values consistent
                 with them and sufficiently complete for the SQL exercises.
                 Keep exactly {TOTAL_DATA_ENTRIES} data entries across the whole database, with realistic table-row
                 ratios. Entity tables must have at least {MIN_ENTITY_TABLE_ROWS} rows and junction tables must
                 have at least {MIN_JUNCTION_TABLE_ROWS} rows.
                 Preserve topic, table names, attributes, types, semantic roles, primary keys, foreign keys,
                 and attribute order.
                 Put exactly one string value in data_points for every attribute, in attribute order.
                 Use valid primary-key values and type-compatible values. Generate orphaned records only by
                 intentionally using foreign-key values absent from the referenced table.
                 Generate at least two distinct values for every domain_measure, at least two categorical/text
                 values where applicable, and varying date/time values. Do not assign arbitrary numeric codes or
                 IDs as the values of domain_measure attributes.
                 Include {ORPHANED_MIN}-{ORPHANED_MAX} orphaned records in 1-to-many relations and the same
                 range in many-to-many relations. Include {UNREFERENCED_MIN}-{UNREFERRED_MAX} unreferenced records
                 in 1-to-many relations and the same range in many-to-many relations.
                 Do not invent columns, tables, or explanations. For people, use varied contextual names and
                 backgrounds without stereotypes or inferred sensitive traits.""",
    model=_COMPLEX_MODEL,
    model_settings=ModelSettings(
        reasoning=Reasoning(
            context="current_turn",
            effort="high"
        )
    ),
    output_type=DatabaseStructure3
)
"""Agent for filling a database with data, used in :func:`db_fill`"""

async def db_fill(db_structure: DatabaseStructure2) -> DatabaseStructure3:
    """Generates data for a given database.

    :param db_structure:
        Database structure.
    :return:
        Database in json format defined by the :data:`example_json`.
    """

    result = await _run_agent(_db_fill_agent,db_structure.model_dump_json())
    return result.final_output


def _check_databases_exist():
    """Checks if databases.db exists."""

    if not os.path.isfile("databases.db"):
        logger.warning("""'databases.db' does not exist. Run 'create_database.py' to create file and log all databases
                        created with DatabAIse.""")


@overload
def namingConventions(s: str) -> str:
    pass
@overload
def namingConventions(s: None) -> None:
    pass
def namingConventions(s) -> str | None:
    """Tries to fit str to SQL naming conventions

    Spaces are replaced with uncerscores, uppercase letters with lowercase
    letters and then everything except numbers, letters and underscores
    removed.
    """

    if s is None:
        return s
    elif isinstance(s, str):
        s = re.sub("[ ]", "_", s.lower())
        return re.sub("[^0123456789abcdefghijklmnopqrstuvwxyz_]", "", s)
    else:
        raise TypeError(f"Expected s to be str or None but got {type(cast(object, s))}")


@overload
def removeApostrophes(s: str) -> str:
    pass
@overload
def removeApostrophes(s: None) -> None:
    pass
def removeApostrophes(s):
    """Removes all apostrophes"""

    if s is None:
        return s
    elif isinstance(s, str):
        return re.sub("[']", "", s)
    else:
        raise TypeError("removeApostrophes only accepts str or None")


@overload
def replaceUmlauts(s: str) -> str:
    pass
@overload
def replaceUmlauts(s: None) -> None:
    pass
def replaceUmlauts(s):
    """Replaces all german umlauts with transliterations"""

    if s is None:
        return s
    elif isinstance(s, str):
        return re.sub("[Ä]", "Ae", re.sub("[Ö]", "Oe", re.sub("[Ü]", "Ue",
               re.sub("[ä]", "ae", re.sub("[ö]", "oe", re.sub("[ü]", "ue",
               re.sub("[ß]", "ss", s)))))))
    else:
        raise TypeError("replaceUmlauts only accepts str or None")


# Load files
try:
    with open("course_db/01Kochbuch.sql") as f:
        course_1_db: str = f.read()
    """Database for control group of study for course 1 (cookbook): 
    :doc:`/templates/course_db_1`
    
    :meta hide-value:"""
    with open("course_db/02Berufsorientierung.sql") as f:
        course_2_db: str = f.read()
    """Database for control group of study for course 2 (career orientation): 
    :doc:`/templates/course_db_2`
    
    :meta hide-value:"""
    with open("course_db/03Nachbarschafts-Bibliothek.sql") as f:
        course_3_db: str = f.read()
    """Database for control group of study for course 3 (library): 
    :doc:`/templates/course_db_3`
    
    :meta hide-value:"""
    with open("course_db/04ÖPNV Frankfurt am Main.sql") as f:
        course_4_db: str = f.read()
    """Database for control group of study for course 4 (public transport in Ffm): 
    :doc:`/templates/course_db_4`
    
    :meta hide-value:"""
    with open("course_db/05Musikarchiv.sql") as f:
        course_5_db: str = f.read()
    """Database for control group of study for course 5 (music archive): 
    :doc:`/templates/course_db_5`
    
    :meta hide-value:"""
    with open("course_db/06MeilensteineDerWeltgeschichte.sql") as f:
        course_6_db: str = f.read()
    """Database for control group of study for course 6 (milestones of history): 
    :doc:`/templates/course_db_6`
    
    :meta hide-value:"""
    with open("course_templates/01Projektion.json") as f:
        course_template_1: CourseTemplate = CourseTemplate.model_validate_json(f.read())
    """Template for projection: :doc:`/templates/course_template_1`
    
    :meta hide-value:"""
    with open("course_templates/02Selektion.json") as f:
        course_template_2: CourseTemplate = CourseTemplate.model_validate_json(f.read())
    """Template for selection: :doc:`/templates/course_template_2`
    
    :meta hide-value:"""
    with open("course_templates/03Sortierung.json") as f:
        course_template_3: CourseTemplate = CourseTemplate.model_validate_json(f.read())
    """Template for sorting: :doc:`/templates/course_template_3`
    
    :meta hide-value:"""
    with open("course_templates/04Aggregatsfunktionen.json") as f:
        course_template_4: CourseTemplate = CourseTemplate.model_validate_json(f.read())
    """Template for aggregate functions: :doc:`/templates/course_template_4`
    
    :meta hide-value:"""
    with open("course_templates/05Join.json") as f:
        course_template_5: CourseTemplate = CourseTemplate.model_validate_json(f.read())
    """Template for joins: :doc:`/templates/course_template_5`
    
    :meta hide-value:"""
    with open("course_templates/06Unterabfragen.json") as f:
        course_template_6: CourseTemplate = CourseTemplate.model_validate_json(f.read())
    """Template for sub queries: :doc:`/templates/course_template_6`
    
    :meta hide-value:"""
except FileNotFoundError as e:
    # readthedocs has problems reading the file paths. This is a simple and inelegant solution.
    logger.warning(repr(e))


if __name__ == "__main__":
    with open("last_run.log", "w") as log_file:
        log_file.truncate()
    #logging.basicConfig()
    _check_databases_exist()
    pages.build()
