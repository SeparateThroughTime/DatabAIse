import unittest

from base_models import Attribute, AttributeRole, DataEntry, Table3, Type
from course_template_schema import (
    COURSE_TEMPLATE_SCHEMA_MATRIX,
    is_domain_numeric_measure,
)
from databaise import (
    _course_table_has_capabilities,
    _domain_measure_usage_errors,
)


class CourseTemplateSchemaTests(unittest.TestCase):
    def _table(self, attributes: list[Attribute], row_count: int = 4) -> Table3:
        return Table3(
            name="test_table",
            attributes=attributes,
            data_entries=[
                DataEntry(data_points=["value"] * len(attributes))
                for _ in range(row_count)
            ],
        )

    def test_matrix_contains_all_six_courses(self) -> None:
        self.assertEqual(set(COURSE_TEMPLATE_SCHEMA_MATRIX), {1, 2, 3, 4, 5, 6})

    def test_primary_key_is_not_a_domain_numeric_measure(self) -> None:
        primary_key = Attribute(
            name="item_id",
            type=Type.INT,
            primary_key=True,
            semantic_role=AttributeRole.OTHER,
        )
        foreign_key = Attribute(
            name="category_id",
            type=Type.INT,
            foreign_key=True,
            semantic_role=AttributeRole.OTHER,
        )

        self.assertFalse(is_domain_numeric_measure(primary_key))
        self.assertFalse(is_domain_numeric_measure(foreign_key))

    def test_course_2_rejects_table_with_only_key_numeric_fields(self) -> None:
        table = self._table([
            Attribute(name="item_id", type=Type.INT, primary_key=True),
            Attribute(name="title", type=Type.VARCHAR, x=100),
            Attribute(name="category", type=Type.VARCHAR, x=100),
            Attribute(name="category_id", type=Type.INT, foreign_key=True),
        ])

        self.assertFalse(_course_table_has_capabilities(table, 2))

    def test_course_2_accepts_meaningful_text_and_numeric_fields(self) -> None:
        table = self._table([
            Attribute(name="item_id", type=Type.INT, primary_key=True),
            Attribute(name="title", type=Type.VARCHAR, x=100),
            Attribute(name="category", type=Type.VARCHAR, x=100),
            Attribute(
                name="price",
                type=Type.DEC,
                x=8,
                y=2,
                semantic_role=AttributeRole.DOMAIN_MEASURE,
            ),
        ])

        self.assertTrue(_course_table_has_capabilities(table, 2))

    def test_course_3_requires_integer_decimal_text_and_date_multiplicity(self) -> None:
        valid_table = self._table([
            Attribute(name="title", type=Type.VARCHAR, x=100),
            Attribute(name="category", type=Type.VARCHAR, x=100),
            Attribute(name="count_a", type=Type.INT, semantic_role=AttributeRole.DOMAIN_MEASURE),
            Attribute(name="count_b", type=Type.INT, semantic_role=AttributeRole.DOMAIN_MEASURE),
            Attribute(name="count_c", type=Type.INT, semantic_role=AttributeRole.DOMAIN_MEASURE),
            Attribute(name="price", type=Type.DEC, x=8, y=2, semantic_role=AttributeRole.DOMAIN_MEASURE),
            Attribute(name="release_date", type=Type.DATE, semantic_role=AttributeRole.DATE),
        ])

        self.assertTrue(_course_table_has_capabilities(valid_table, 3))

    def test_sql_usage_rejects_primary_key_arithmetic_and_aggregates(self) -> None:
        table = self._table([
            Attribute(name="item_id", type=Type.INT, primary_key=True),
            Attribute(
                name="price",
                type=Type.DEC,
                x=8,
                y=2,
                semantic_role=AttributeRole.DOMAIN_MEASURE,
            ),
        ])
        from base_models import DatabaseStructure3
        database = DatabaseStructure3.model_construct(topic="test", tables=[table])

        self.assertTrue(
            _domain_measure_usage_errors("SELECT item_id * 2 FROM test_table;", database)
        )
        self.assertTrue(
            _domain_measure_usage_errors("SELECT SUM(item_id) FROM test_table;", database)
        )
        self.assertFalse(
            _domain_measure_usage_errors("SELECT SUM(price) FROM test_table;", database)
        )


if __name__ == "__main__":
    unittest.main()
