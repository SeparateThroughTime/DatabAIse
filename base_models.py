"""Module for all BaseModels that are used for structured AI output.
"""

from enum import StrEnum
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field, model_validator

from logger_module import DatabAIseLogger

logger = DatabAIseLogger(__name__)


class Course(BaseModel):
    """BaseModel for Courses.

    :ivar story: Underlying story for the course.
    :ivar exercises: List of exercises.
    """

    story: str
    exercises: list[str]


class CourseTableSelection(BaseModel):
    """Table names selected for one course."""

    table_names: list[str]


class _Solution(BaseModel):
    """BaseModel for single exercise solutions with 'text' boolean to indicate
    complexity of the exercise.

    Abstract and concrete solutions can both use this model.

    :ivar sql_query: Query of exercise.
    :ivar text:
        Boolean to indicate complexity of the exercise. See
        :doc:`/templates/course_templates` for more information.
    """

    sql_query: str
    text: bool


class CourseTemplate(BaseModel):
    """BaseModel for course templates.

    Abstract templates and concrete templates (sample solutions) can both use
    this model.

    :ivar exercise_solutions: List of exercise solutions.
    """

    exercise_solutions: list[_Solution]


class EntityMeaning(BaseModel):
    """Meaning of one entity/table in the exact database domain."""

    table_name: str
    meaning: str


class AttributeMeaning(BaseModel):
    """Meaning of one attribute within a specific table."""

    table_name: str
    attribute_name: str
    meaning: str


class VocabularyEntry(BaseModel):
    """One domain-specific term and its exact meaning."""

    term: str
    meaning: str


class ForbiddenSynonym(BaseModel):
    """Terms that must not replace an exact domain term."""

    exact_term: str
    forbidden_terms: list[str]


class DatabaseContext(BaseModel):
    """Domain guidance shared by database and course generation agents.

    :ivar domain_summary: Short description of the exact domain represented.
    :ivar entity_meanings: Meanings of entity/table names in this domain.
    :ivar attribute_meanings: Meanings of attributes within their tables.
    :ivar vocabulary: Domain-specific terms and their exact meanings.
    :ivar forbidden_synonyms: Forbidden substitutions for exact domain terms.
    :ivar out_of_scope: User-identified exclusions used as modeling guidance.
    """

    domain_summary: str
    entity_meanings: list[EntityMeaning] = Field(default_factory=list[EntityMeaning])
    attribute_meanings: list[AttributeMeaning] = Field(default_factory=list[AttributeMeaning])
    vocabulary: list[VocabularyEntry] = Field(default_factory=list[VocabularyEntry])
    forbidden_synonyms: list[ForbiddenSynonym] = Field(default_factory=list[ForbiddenSynonym])
    out_of_scope: list[str] = Field(default_factory=list)


class DataEntry(BaseModel):
    """BaseModel for data entries.

    :ivar data_points: List of data points.
    """

    data_points: list[str] = Field(
        description="One value for each table attribute, in the same order as the attributes."
    )


class Type(StrEnum):
    """Enum with all allowed datatypes for the database."""

    VARCHAR = "VARCHAR"
    TEXT = "TEXT"
    BOOL = "BOOL"
    INT = "INT"
    DEC = "DEC"
    DATE = "DATE"
    DATETIME = "DATETIME"
    TIME = "TIME"
    YEAR = "YEAR"


class Attribute(BaseModel):
    """BaseModel for attributes.

    :ivar name: Name of the attribute.
    :ivar type: Type of the attribute.
    :ivar x: First optional parameter for the type.
    :ivar y: Second optional parameter for the type.
    :ivar primary_key: Optional bool to indicate primary keys
    :ivar foreign_ref: Optional tuple to reference table and attribute of foreign key.
    """

    name: str
    type: Type
    x: int | None = None
    y: int | None = None
    primary_key: bool = False
    foreign_key: bool = False
    foreign_ref_table_name: str | None = None
    foreign_ref_attribute_name: str | None = None


T = TypeVar("T", bound=Any)

class Table0(BaseModel, Generic[T]):

    attributes: T
    name: str

class Table1(Table0[list[str]]):
    """BaseModel for tables with only there attribute names.

    :ivar name: Name of the table.
    :ivar attributes: List of attribute names.
    """


class Table2(Table0[list[Attribute]]):
    """BaseModel for tables with full attributes.

    :ivar name: Name of the table.
    :ivar attributes: List of attributes.
    """


    def get_primary_key_indices(self) -> list[int]:
        return [i for i, attribute in enumerate(self.attributes) if attribute.primary_key]

    def get_foreign_key_indices(self) -> list[int]:
        return [i for i, attribute in enumerate(self.attributes) if attribute.foreign_key]

    def get_attribute_index(self, attribute_name: str) -> int:
        try:
            return next(i for i in range(len(self.attributes)) if self.attributes[i].name == attribute_name)
        except StopIteration:
            raise ValueError(f"Attribute not found: {attribute_name}")

    def get_attribute(self, attribute_name: str) -> Attribute:
        try:
            return next(attribute for attribute in self.attributes if attribute.name == attribute_name)
        except StopIteration:
            raise ValueError(f"Attribute not found: {attribute_name}")


class Table3(Table2):
    """BaseModel for tables with data.

    :ivar data_entries: List of data entries.
    """

    data_entries: list[DataEntry]

    @model_validator(mode="after")
    def validate_data_entry_len(self) -> "Table3":
        attribute_count = len(self.attributes)
        for index, entry in enumerate(self.data_entries):
            if len(entry.data_points) != attribute_count:
                raise ValueError(
                    f"data_entries[{index}] has {len(entry.data_points)} values, "
                    f"but table {self.name!r} has {attribute_count} attributes"
                )
        return self

    def get_column(self, index: int) -> list[str]:
        return [entry.data_points[index] for entry in self.data_entries]


class DatabaseStructure0(BaseModel):
    """BaseModel for first step where AI only generates table names.

    :ivar topic: Topic of the database.
    :ivar tables: List of table names."""
    topic: str
    tables: list[str]
    context: DatabaseContext | None = None


class DatabaseTableClassification(BaseModel):
    """Classifies generated tables as domain entities or relationship tables."""

    entity_tables: list[str]
    relationship_tables: list[str]


class DatabaseStructure1(BaseModel):
    """BaseModel for second step where AI generates attribute names.

    :ivar topic: Topic of the database.
    :ivar tables: List of tables.
    """

    topic: str
    tables: list[Table1]
    context: DatabaseContext | None = None


class DatabaseStructure2(BaseModel):
    """BaseModel for a database structure without data.

    :ivar topic: Topic of the database.
    :ivar tables: List of tables.
    """

    topic: str
    tables: list[Table2]
    context: DatabaseContext | None = None


ORPHANED_MIN = 3
ORPHANED_MAX = 5
UNREFERENCED_MIN = 2
UNREFERRED_MAX = 3


class DatabaseStructure3(BaseModel):
    """Basemodel for database with data.

    :ivar topic: Topic of the database.
    :ivar tables: List of tables.
    """

    topic: str
    tables: list[Table3]
    context: DatabaseContext | None = None

    @model_validator(mode="after")
    def validate_stray_records(self) -> "DatabaseStructure3":
        entity_tables, junction_tables = self.split_entity_junction_tables()
        one_many_orphaned, one_many_unreferenced = self._count_stray_records(
            entity_tables)
        many_many_orphaned, many_many_unreferenced = self._count_stray_records(
            junction_tables)

        exceptions = [val_exc for val_exc, condition in [
            (ValueError(f"Only {one_many_orphaned} orphaned records found in one-to-many relations. "
                        f"{ORPHANED_MIN} are expected."),
             one_many_orphaned < ORPHANED_MIN),
            (ValueError(f"Only {many_many_orphaned} orphaned records found in many-to-many relations. "
                        f"{ORPHANED_MIN} are expected."),
             many_many_orphaned < ORPHANED_MIN),
            (ValueError(f"Only {one_many_unreferenced} unreferenced records found in one-to-many relations. "
                        f"{UNREFERENCED_MIN} are expected."),
             one_many_unreferenced < UNREFERENCED_MIN),
            (ValueError(f"Only {many_many_unreferenced} unreferenced records found in many-to-many relations. "
                        f"{UNREFERENCED_MIN} are expected."),
             many_many_unreferenced < UNREFERENCED_MIN)]
            if condition]
        if exceptions:
            raise ExceptionGroup(
                "One or more errors depending stray record validation occurred.", exceptions)

        return self

    def split_entity_junction_tables(self) -> tuple[list[Table3], list[Table3]]:
        entity_tables: list[Table3] = []
        junction_tables: list[Table3] = []
        for table in self.tables:
            primary_foreign_key_counter = 0
            for attribute in table.attributes:
                if attribute.primary_key and attribute.foreign_key:
                    primary_foreign_key_counter += 1
            if primary_foreign_key_counter >= 1:
                junction_tables.append(table)
            else:
                entity_tables.append(table)
        return entity_tables, junction_tables

    def _count_stray_records(self, table_selection: list[Table3]) -> tuple[int, int]:
        orphaned = 0
        unreferenced = 0
        for table in table_selection:
            for foreign_key_index in table.get_foreign_key_indices():
                foreign_keys = table.get_column(foreign_key_index)
                foreign_ref_table_name = table.attributes[foreign_key_index].foreign_ref_table_name
                assert foreign_ref_table_name is not None
                ref_table = self.get_table(foreign_ref_table_name)
                ref_attribute_name = table.attributes[foreign_key_index].foreign_ref_attribute_name
                assert ref_attribute_name is not None
                ref_ids = ref_table.get_column(
                    ref_table.get_attribute_index(ref_attribute_name))
                for foreign_key in foreign_keys:
                    if foreign_key not in ref_ids:
                        orphaned += 1
                for referenced_id in ref_ids:
                    if referenced_id not in foreign_keys:
                        unreferenced += 1
        return orphaned, unreferenced

    def get_table(self, table_name: str) -> Table3:
        try:
            return next(table for table in self.tables if table.name == table_name)
        except StopIteration:
            print(f"Available tables: {[table.name for table in self.tables]}")
            raise ValueError(f"Table '{table_name}' not found\n"
                             f"Available tables: {[table.name for table in self.tables]}")
