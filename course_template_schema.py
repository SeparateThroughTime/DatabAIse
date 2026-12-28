"""Schema capabilities required by the six course exercise templates.

This module is the specification for template coverage. It deliberately does
not perform validation; later steps use this matrix for schema checks.
"""

from typing import Final

from base_models import Attribute, AttributeRole, Table3


TEXT_TYPES: Final[frozenset[str]] = frozenset({"VARCHAR", "TEXT"})
INTEGER_TYPES: Final[frozenset[str]] = frozenset({"INT"})
DECIMAL_TYPES: Final[frozenset[str]] = frozenset({"DEC"})
NUMERIC_MEASURE_TYPES: Final[frozenset[str]] = frozenset({"INT", "DEC", "YEAR"})
DATE_TYPES: Final[frozenset[str]] = frozenset({"DATE", "DATETIME", "TIME", "YEAR"})


def is_domain_numeric_measure(attribute: Attribute) -> bool:
    """Return whether an attribute is eligible for numeric exercise operations."""

    if attribute.primary_key or attribute.foreign_key:
        return False
    if attribute.semantic_role is not None:
        return (
            attribute.semantic_role == AttributeRole.DOMAIN_MEASURE
            and attribute.type.value in NUMERIC_MEASURE_TYPES
        )
    return attribute.type.value in NUMERIC_MEASURE_TYPES


def is_domain_text_attribute(attribute: Attribute) -> bool:
    """Return whether an attribute is eligible as domain text/categorical data."""

    if attribute.primary_key or attribute.foreign_key:
        return False
    if attribute.semantic_role is not None:
        return (
            attribute.semantic_role in {AttributeRole.TEXT, AttributeRole.CATEGORY}
            and attribute.type.value in TEXT_TYPES
        )
    return attribute.type.value in TEXT_TYPES


def is_domain_date_attribute(attribute: Attribute) -> bool:
    """Return whether an attribute is eligible for date/time exercises."""

    if attribute.primary_key or attribute.foreign_key:
        return False
    if attribute.semantic_role is not None:
        return (
            attribute.semantic_role == AttributeRole.DATE
            and attribute.type.value in DATE_TYPES
        )
    return attribute.type.value in DATE_TYPES


def domain_numeric_measures(table: Table3) -> list[Attribute]:
    """Return the table attributes eligible as domain numeric measures."""

    return [
        attribute
        for attribute in table.attributes
        if is_domain_numeric_measure(attribute)
    ]


COURSE_TEMPLATE_SCHEMA_MATRIX: Final[dict[int, dict[str, object]]] = {
    1: {
        "name": "Projektion",
        "table_scope": "one_table",
        "tables": {"minimum": 1, "maximum": 1},
        "attributes": {
            "table_minimum": 5,
            "text_non_key_minimum": 2,
            "numeric_measure_minimum": 2,
            "other_meaningful_minimum": 1,
        },
        "operations": (
            "select",
            "distinct",
            "alias",
            "text_concatenation",
            "numeric_addition",
            "numeric_multiplication",
        ),
        "domain_placeholder_roles": {
            "Spalte1-Spalte5": "meaningful selected attribute",
            "NeuerName": "projection alias",
        },
        "data_conditions": ("at_least_one_row", "vary_text", "vary_numeric_measures"),
        "key_usage": "keys_may_identify_rows_but_not_values_for_arithmetic",
    },
    2: {
        "name": "Selektion",
        "table_scope": "one_table",
        "tables": {"minimum": 1, "maximum": 1},
        "attributes": {
            "table_minimum": 4,
            "text_non_key_minimum": 2,
            "numeric_measure_minimum": 1,
            "nullable_non_key_minimum": 1,
        },
        "operations": (
            "where",
            "equality",
            "comparison",
            "like",
            "between",
            "and",
            "or",
            "in",
            "is_null",
            "not_like",
            "distinct",
        ),
        "domain_placeholder_roles": {
            "Textspalte": "non-key text attribute",
            "Zahlenspalte": "non-key numeric measure",
            "Varchar": "representative literal text value",
            "Int": "representative in-range integer literal",
            "Int1-Int3": "distinct values or boundaries for numeric conditions",
        },
        "data_conditions": (
            "at_least_one_row",
            "match_at_least_one_text_filter",
            "match_at_least_one_numeric_range",
            "include_non_null_and_nullable_values",
        ),
        "key_usage": "keys_may_support_equality_but_not_measure_filters",
    },
    3: {
        "name": "Sortierung",
        "table_scope": "one_table",
        "tables": {"minimum": 1, "maximum": 1},
        "attributes": {
            "table_minimum": 5,
            "text_non_key_minimum": 2,
            "int_non_key_minimum": 3,
            "decimal_non_key_minimum": 1,
            "date_non_key_minimum": 1,
            "numeric_measure_minimum": 3,
        },
        "operations": (
            "order_by_asc",
            "order_by_desc",
            "multi_column_sort",
            "text_filter",
            "numeric_filter",
            "date_sort",
            "numeric_arithmetic",
            "distinct",
        ),
        "domain_placeholder_roles": {
            "VarcharSpalte": "non-key text sort attribute",
            "IntSpalte": "non-key integer sort attribute",
            "IntSpalte1-IntSpalte3": "three distinct non-key integer attributes",
            "FloatSpalte": "non-key DEC sort/filter attribute",
            "DatumsSpalte": "non-key DATE, DATETIME, TIME, or YEAR sort attribute",
            "Spalte1 Typ Int": "non-key integer arithmetic operand",
        },
        "data_conditions": (
            "at_least_four_rows",
            "vary_integer_values",
            "vary_decimal_values",
            "vary_text_values",
            "vary_date_values",
        ),
        "key_usage": "keys_may_break_ties_but_sort_objectives_use_domain_attributes",
    },
    4: {
        "name": "Aggregatsfunktionen",
        "table_scope": "one_table",
        "tables": {"minimum": 1, "maximum": 1},
        "attributes": {
            "table_minimum": 3,
            "numeric_measure_minimum": 1,
            "grouping_text_minimum": 1,
            "filter_attribute_minimum": 1,
        },
        "operations": (
            "count",
            "count_non_null",
            "max",
            "min",
            "sum",
            "avg",
            "group_by",
            "having",
            "round",
            "numeric_difference",
        ),
        "domain_placeholder_roles": {
            "Zahlenspalte": "non-key numeric measure",
            "Gruppenspalte": "meaningful categorical or text attribute",
            "Filterspalte": "non-key attribute for HAVING/WHERE conditions",
            "Nachkommastellen": "literal rounding precision",
            "Int": "representative in-range integer literal",
        },
        "data_conditions": (
            "at_least_three_rows",
            "at_least_two_groups",
            "vary_measure_values",
            "include_filter_matches",
        ),
        "key_usage": "COUNT(*) and COUNT(pk) are valid; IDs are not aggregate measures",
    },
    5: {
        "name": "Join",
        "table_scope": "relationships",
        "tables": {"minimum": 2, "maximum": 8},
        "attributes": {
            "entity_pair_minimum": 2,
            "text_non_key_per_entity_minimum": 1,
            "numeric_measure_minimum": 1,
        },
        "relationships": {
            "direct_foreign_key": "at_least_one",
            "junction_many_to_many": "at_least_one",
            "recursive_foreign_key": "at_least_one",
        },
        "operations": (
            "inner_join",
            "left_join",
            "many_to_many_join",
            "recursive_join",
            "where",
            "distinct",
            "group_by",
            "having",
            "count",
            "avg",
            "order_by",
        ),
        "domain_placeholder_roles": {
            "Tabelle1/Tabelle2": "related entity tables",
            "Relationstabelle": "junction table with two foreign keys",
            "Primaerschluessel": "primary key for joins",
            "Fremdschluessel": "foreign key for joins",
            "Zahlenspalte": "non-key numeric measure",
            "Textspalte": "non-key text attribute",
        },
        "data_conditions": (
            "at_least_one_matching_join_row",
            "at_least_one_unmatched_row_for_left_join",
            "at_least_two_groups",
            "vary_numeric_measure",
        ),
        "key_usage": "keys_are_join_identifiers; numeric_measures_must_be_non_key",
    },
    6: {
        "name": "Unterabfragen",
        "table_scope": "relationships",
        "tables": {"minimum": 2, "maximum": 8},
        "attributes": {
            "outer_entity_minimum": 1,
            "text_non_key_minimum": 2,
            "numeric_measure_minimum": 2,
        },
        "relationships": {
            "outer_foreign_key": "at_least_one",
            "inner_foreign_key": "at_least_one",
            "junction_many_to_many": "supported_when_topic_needs_it",
        },
        "operations": (
            "scalar_subquery",
            "avg_subquery",
            "max_subquery",
            "in_subquery",
            "exists",
            "not_exists",
            "correlated_subquery",
            "derived_table",
            "join_subquery",
            "grouped_subquery",
            "count_subquery",
            "order_by",
        ),
        "domain_placeholder_roles": {
            "Tabelle1": "outer entity",
            "Tabelle2": "inner or comparison entity",
            "Primaerschluessel": "correlation key",
            "FremdschluesselZuTabelle1/Tabelle2": "relationship keys",
            "Zahlenspalte": "non-key numeric measure on both sides when used",
            "Textspalte": "non-key text filter",
            "Relationstabelle": "junction table for derived join/subqueries",
        },
        "data_conditions": (
            "at_least_one_matching_row",
            "at_least_one_nonmatching_or_nonexistent_row",
            "at_least_one_inner_row_per_outer_group",
            "vary_numeric_measures",
        ),
        "key_usage": "keys_correlate_and_join; aggregate_and_comparison_measures_must_be_non_key",
    },
}
