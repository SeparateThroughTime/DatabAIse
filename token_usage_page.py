"""Page for exploring recorded AI token usage."""

import sqlite3
from collections.abc import MutableMapping
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, override

from nicegui import Client, ui

import pages

TOKEN_TRACKER_DB = Path("token_tracker.db")
UNKNOWN_MODEL = "Unbekannt (ältere Aufzeichnung)"
MODEL_PRICING_USD_PER_MILLION = {
    "gpt-6-luna": (Decimal("0.10"), Decimal("0.50")),
}
USD_PER_EUR = Decimal("1.0865")
EXCHANGE_RATE_DATE = "07.12.2026"
PRICING_SOURCE_URL = "https://developers.openai.com/api/docs/pricing"
EXCHANGE_RATE_SOURCE_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"

_USAGE_TABLE_COLUMNS = [
    {"name": "agent_name", "label": "Agent", "field": "agent_name", "align": "left"},
    {"name": "model", "label": "Modell", "field": "model", "align": "left"},
    {"name": "input_tokens", "label": "Eingabe-Token", "field": "input_tokens", "align": "right"},
    {"name": "output_tokens", "label": "Ausgabe-Token", "field": "output_tokens", "align": "right"},
    {"name": "total_tokens", "label": "Gesamt-Token", "field": "total_tokens", "align": "right"},
    {"name": "cost", "label": "Kosten (EUR)", "field": "cost", "align": "right"},
]


class TokenUsagePage(pages.Page, MutableMapping[str, Any]):
    """Display token usage totals, models, estimated costs, and cumulative usage per agent."""

    def __init__(self, control_group: bool = False, client: Client | None = None):

        self.__overview_options: dict[str, Any] = {}

        self._start_date: str = (date.today() - timedelta(days=29)).isoformat()
        self._end_date: str = date.today().isoformat()
        self._overview_empty_visible: bool = False
        self._overview_cost_label_text: str = ""
        self._overview_table_rows: list[dict[str, Any]] = [{}]
        self._agent_names: list[str]
        self._agent_charts: list[TokenUsagePage._AgentChart] = []
        self._agent_empty_labels: list[TokenUsagePage._AgentEmptyLabel] = []
        self._agent_tables: list[TokenUsagePage._AgentTable] = []
        self._agent_cost_labels: list[TokenUsagePage._AgentCostLabel] = []

        super().__init__(control_group=control_group, client=client)


    def _nav_list_setter(self, val: None) -> None:
        self._nav_list = [pages.Pages.HOME, pages.Pages.TOKEN_TRACKER]


    @property
    def _overview_options(self) -> dict[str, Any]:
            return self.__overview_options
    @_overview_options.setter
    def _overview_options(self, val: dict[str, Any]) -> None:
            agent_names = list(val)
            self.__overview_options = {
                "tooltip": {"trigger": "axis"},
                "xAxis": {
                    "type": "category",
                    "data": agent_names,
                    "axisLabel": {"interval": 0, "rotate": 25},
                },
                "yAxis": {"type": "value", "name": "Tokens"},
                "series": [{
                    "name": "Gesamtnutzung",
                    "type": "bar",
                    "data": [val[name] for name in agent_names],
                }],
            }

    @override
    def save_progress(self) -> None:
        pass

    @override
    def get_page(self) -> None:
        self._agent_names = self._load_agent_names()

        with pages.MainCard(), ui.column().classes("w-full"):
            ui.markdown("KI-Nutzung")
            ui.label("Zeitraum für alle Tabs").classes("text-h6")
            with ui.row().classes("w-full items-end gap-4"):
                ui.date_input(label="Zeitraum", range_input=True).bind_value(
                    self, "date", 
                    forward=lambda x: [x.split(' - ')[0], x.split(' - ')[1]] if isinstance(x, str) and ' - ' in x 
                        else [x] if isinstance(x, str) else  None,
                    backward=lambda x: x[0] if x and x[1] is None else f"{x[0]} - {x[1]}" if x else None)
                ui.button("Anwenden", on_click=self._apply_window)
            ui.label(
                "Kosten sind Schätzungen nach dem OpenAI-Standardpreis pro 1 Mio. Token "
                    "für kurze Kontexte, umgerechnet in EUR zum EZB-Referenzkurs vom "
                    f"{EXCHANGE_RATE_DATE} (1 EUR = {USD_PER_EUR} USD); "
                    "Cache- und Sondertarife werden nicht berücksichtigt."
            )
            ui.link("Aktuelle OpenAI-Preise", PRICING_SOURCE_URL, new_tab=True)
            ui.link("EZB-Referenzkurs", EXCHANGE_RATE_SOURCE_URL, new_tab=True)

            with ui.tabs().props('align=center content-class="flex-wrap h-auto"').classes(
                "w-full h-auto"
            ) as tabs:
                ui.tab("overview", label="Übersicht")
                agent_tab_keys = {
                    f"agent_{index}": name
                    for index, name in enumerate(self._agent_names)
                }
                for tab_key, agent_name in agent_tab_keys.items():
                    ui.tab(tab_key, label=agent_name)

            with ui.tab_panels(tabs, value="overview").classes("w-full"):
                with ui.tab_panel("overview"):
                    ui.label("Keine Aufrufe im gewählten Zeitraum.").bind_visibility_from(self, "overview_empty_visible")
                    self._overview_cost_label = ui.label("Gesamtkosten aller Agenten: 0,00000000 €").classes("text-h6"
                        ).bind_text_from(self, "overview_cost_label_text")
                    self._overview_chart()
                    self._overview_table()

                for tab_key, agent_name in agent_tab_keys.items():
                    with ui.tab_panel(tab_key):
                        self._agent_empty_labels.append(self._AgentEmptyLabel(self))
                        self._agent_charts.append(self._AgentChart(agent_name))
                        self._agent_cost_labels.append(TokenUsagePage._AgentCostLabel(self))
                        self._agent_tables.append(TokenUsagePage._AgentTable())

        self._apply_window()


    @ui.refreshable_method
    def _overview_table(self) -> None:
        ui.table(columns=_USAGE_TABLE_COLUMNS, rows=self._overview_table_rows).classes("w-full")


    @ui.refreshable_method
    def _overview_chart(self) -> None:
        ui.echart(self._overview_options).classes("w-full h-96")


    class _AgentTable:

        def __init__(self):
            self._rows: list[dict[str, Any]] = [{}]
            self._agent_table()


        def refresh(self, rows: list[dict[str, Any]]):
            self._rows = rows
            self._agent_table.refresh()


        @ui.refreshable_method
        def _agent_table(self):
            ui.table(columns=_USAGE_TABLE_COLUMNS, rows=self._rows).classes("w-full")


    class _AgentCostLabel:

        __id_counter: int = 0

        def __init__(self, token_usage_page: "TokenUsagePage"):
            self.text: str = "Gesamtkosten aller Aufrufe: 0,00000000 €"
            self._id = TokenUsagePage._AgentCostLabel.__id_counter
            TokenUsagePage._AgentCostLabel.__id_counter += 1
            ui.label(self.text).classes("text-h6").bind_visibility_from(token_usage_page, f"agent_cost_text_{self._id}")


    class _AgentChart:

        agent_name: str

        __agent_options: dict[str, Any]
        @property
        def _agent_options(self) -> dict[str, Any]:
            return self.__agent_options
        @_agent_options.setter
        def _agent_options(self, val: tuple[date, date, list[tuple[str, int, int, int]]] | None) -> None:
                    if val:
                        start_date, end_date, daily_usage = val
                    else:
                        self.__agent_options = {}
                        return
                    
                    usage_by_day = {
                        day: (input_tokens, output_tokens, total_tokens)
                        for day, input_tokens, output_tokens, total_tokens in daily_usage
                    }
                    days: list[str] = []
                    input_totals: list[int] = []
                    output_totals: list[int] = []
                    cumulative_totals: list[int] = []
                    input_total = 0
                    output_total = 0
                    total = 0
                    current_day = start_date
            
                    while current_day <= end_date:
                        day = current_day.isoformat()
                        day_input, day_output, day_total = usage_by_day.get(day, (0, 0, 0))
                        input_total += day_input
                        output_total += day_output
                        total += day_total
                        days.append(day)
                        input_totals.append(input_total)
                        output_totals.append(output_total)
                        cumulative_totals.append(total)
                        current_day += timedelta(days=1)
            
                    self.__agent_options = {
                        "tooltip": {"trigger": "axis"},
                        "legend": {"data": ["Eingabe", "Ausgabe", "Gesamt"]},
                        "xAxis": {"type": "category", "data": days},
                        "yAxis": {"type": "value", "name": "Kumulierte Tokens"},
                        "series": [
                            {"name": "Eingabe", "type": "line", "showSymbol": False, "data": input_totals},
                            {"name": "Ausgabe", "type": "line", "showSymbol": False, "data": output_totals},
                            {"name": "Gesamt", "type": "line", "showSymbol": False, "data": cumulative_totals},
                        ],
                        "title": {"text": self.agent_name, "left": "center"},
                    }
        

        def __init__(self, agent_name: str) -> None:
            self.agent_name = agent_name
            self._agent_options = None
            self._agent_chart()


        def refresh(self, start_date: date, end_date: date, daily_usage: list[tuple[str, int, int, int]]) -> None:
            self._agent_options = (start_date, end_date, daily_usage)
            self._agent_chart.refresh()

        
        @ui.refreshable_method
        def _agent_chart(self) -> None:
            ui.echart(self._agent_options).classes("w-full h-96")


    class _AgentEmptyLabel:

        __id_counter: int = 0

        def __init__(self, token_usage_page: "TokenUsagePage") -> None:
            self._id: int = TokenUsagePage._AgentEmptyLabel.__id_counter
            self.visible: bool
            TokenUsagePage._AgentEmptyLabel.__id_counter += 1
            ui.label("Keine Aufrufe im gewählten Zeitraum.").bind_visibility_from(token_usage_page, f"agent_empty_visible_{self._id}")


    def _apply_window(self) -> None:

        try:
            start_date = date.fromisoformat(self._start_date)
            end_date = date.fromisoformat(self._end_date)
        except ValueError:
            ui.notify("Bitte einen gültigen Zeitraum auswählen.", type="negative")
            return

        if start_date > end_date:
            ui.notify("Das Startdatum muss vor oder am Enddatum liegen.", type="negative")
            return

        period_totals = self._load_overview_totals(start_date, end_date)
        overview_totals = {
            agent_name: period_totals.get(agent_name, 0)
            for agent_name in self._agent_names
        }
        self._overview_options = overview_totals
        self._overview_chart.refresh()
        self._overview_empty_visible = not any(overview_totals.values())
        overview_usage = self._load_usage_by_model(start_date, end_date)
        self._overview_cost_label_text = self._format_total_cost(
            overview_usage, "Gesamtkosten aller Agenten"
        )
        self._overview_table_rows = self._format_usage_rows(
            overview_usage
        )
        self._overview_table.refresh()

        for agent_chart, agent_empty_label, agent_table, agent_cost_label in zip(
            self._agent_charts, self._agent_empty_labels, self._agent_tables, self._agent_cost_labels
        ):
            daily_usage = self._load_daily_usage(agent_chart.agent_name, start_date, end_date)
            agent_chart.refresh(start_date, end_date, daily_usage)
            agent_empty_label.visible = not daily_usage
            agent_usage = self._load_usage_by_model(
                start_date, end_date, agent_chart.agent_name
            )
            agent_cost_label.text = self._format_total_cost(agent_usage, "Gesamtkosten aller Aufrufe")
            agent_table.refresh(self._format_usage_rows(agent_usage))


    def _load_agent_names(self) -> list[str]:
            if not TOKEN_TRACKER_DB.is_file():
                return []
    
            with closing(sqlite3.connect(TOKEN_TRACKER_DB)) as connection:
                table_exists = connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ai_calls'"
                ).fetchone()
                if table_exists is None:
                    return []
                rows = connection.execute(
                    "SELECT DISTINCT agent_name FROM ai_calls ORDER BY agent_name"
                ).fetchall()
            return [row[0] for row in rows]
    

    @staticmethod
    def _estimate_cost_eur(model_name: str, input_tokens: int, output_tokens: int) -> Decimal | None:
        pricing = MODEL_PRICING_USD_PER_MILLION.get(model_name)
        if pricing is None:
            return None
        input_price, output_price = pricing
        return (
            Decimal(input_tokens) * input_price + Decimal(output_tokens) * output_price
        ) / (Decimal(1_000_000) * USD_PER_EUR)

    @staticmethod
    def _format_eur(amount: Decimal) -> str:
        return f"{amount:.8f}".replace(".", ",") + " €"

    @staticmethod
    def _format_total_cost(
        usage: list[tuple[str, str, int, int, int]],
        label: str,
    ) -> str:
        total_cost = Decimal(0)
        has_unpriced_model = False
        for _, model_name, input_tokens, output_tokens, _ in usage:
            cost = TokenUsagePage._estimate_cost_eur(model_name, input_tokens, output_tokens)
            if cost is None:
                has_unpriced_model = True
            else:
                total_cost += cost
        if has_unpriced_model:
            return (
                f"{label} (unbekannte Modelle ausgeschlossen): "
                f"{TokenUsagePage._format_eur(total_cost)}"
            )
        return f"{label}: {TokenUsagePage._format_eur(total_cost)}"

    @staticmethod
    def _format_usage_rows(
        usage: list[tuple[str, str, int, int, int]],
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for agent_name, model_name, input_tokens, output_tokens, total_tokens in usage:
            total_cost = TokenUsagePage._estimate_cost_eur(
                model_name, input_tokens, output_tokens
            )
            if total_cost is None:
                cost = "Nicht verfügbar"
            else:
                cost = TokenUsagePage._format_eur(total_cost)
            rows.append(
                {
                    "agent_name": agent_name,
                    "model": model_name or UNKNOWN_MODEL,
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": total_tokens,
                    "cost": cost,
                }
            )
        return rows

    @staticmethod
    def _load_usage_by_model(
        start_date: date,
        end_date: date,
        agent_name: str | None = None,
    ) -> list[tuple[str, str, int, int, int]]:
        if not TOKEN_TRACKER_DB.is_file():
            return []

        with closing(sqlite3.connect(TOKEN_TRACKER_DB)) as connection:
            if not TokenUsagePage._has_ai_calls_table(connection):
                return []
            columns = {
                row[1] for row in connection.execute("PRAGMA table_info(ai_calls)")
            }
            model_expression = "model" if "model" in columns else "NULL"
            query = f"""
                SELECT agent_name, COALESCE({model_expression}, ''),
                       SUM(input_tokens), SUM(output_tokens), SUM(total_tokens)
                FROM ai_calls
                WHERE date(timestamp) BETWEEN ? AND ?
            """
            parameters: list[str] = [start_date.isoformat(), end_date.isoformat()]
            if agent_name is not None:
                query += " AND agent_name = ?"
                parameters.append(agent_name)
            query += f"""
                GROUP BY agent_name, COALESCE({model_expression}, '')
                ORDER BY agent_name, COALESCE({model_expression}, '')
            """
            rows = connection.execute(query, parameters).fetchall()
        return rows

    @staticmethod
    def _load_overview_totals(start_date: date, end_date: date) -> dict[str, int]:
        if not TOKEN_TRACKER_DB.is_file():
            return {}

        with closing(sqlite3.connect(TOKEN_TRACKER_DB)) as connection:
            if not TokenUsagePage._has_ai_calls_table(connection):
                return {}
            rows = connection.execute(
                """
                SELECT agent_name, SUM(total_tokens)
                FROM ai_calls
                WHERE date(timestamp) BETWEEN ? AND ?
                GROUP BY agent_name
                ORDER BY agent_name
                """,
                (start_date.isoformat(), end_date.isoformat()),
            ).fetchall()
        return {agent_name: total_tokens for agent_name, total_tokens in rows}

    @staticmethod
    def _load_daily_usage(
        agent_name: str,
        start_date: date,
        end_date: date,
    ) -> list[tuple[str, int, int, int]]:
        if not TOKEN_TRACKER_DB.is_file():
            return []

        with closing(sqlite3.connect(TOKEN_TRACKER_DB)) as connection:
            if not TokenUsagePage._has_ai_calls_table(connection):
                return []
            rows = connection.execute(
                """
                SELECT date(timestamp), SUM(input_tokens), SUM(output_tokens), SUM(total_tokens)
                FROM ai_calls
                WHERE agent_name = ? AND date(timestamp) BETWEEN ? AND ?
                GROUP BY date(timestamp)
                ORDER BY date(timestamp)
                """,
                (agent_name, start_date.isoformat(), end_date.isoformat()),
            ).fetchall()
        return rows

    @staticmethod
    def _has_ai_calls_table(connection: sqlite3.Connection) -> bool:
        return connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ai_calls'"
        ).fetchone() is not None


    def __getitem__(self, key: str) -> Any:
        if key == "date":
            return [self._start_date, self._end_date]
        elif key.startswith("agent_empty_visible_"):
            try:
                index = int(key.split("_")[-1])
                return self._agent_empty_labels[index].visible
            except (ValueError, IndexError):
                raise KeyError(f"{key} not found in TokenUsagePage.")
        elif key == "overview_empty_visible":
            return self._overview_empty_visible
        elif key == "overview_cost_label_text":
            return self._overview_cost_label_text
        elif key.startswith("agent_cost_text_"):
            try:
                index = int(key.split("_")[-1])
                return self._agent_cost_labels[index].text
            except (ValueError, IndexError):
                raise KeyError(f"{key} not found in TokenUsagePage.")
        else:
            raise KeyError(f"{key} not found in TokenUsagePage.")


    def __setitem__(self, key: str, value: object) -> None:
            match key:
                case "date":
                    if value is None:
                        return
                    if isinstance(value, type([self._start_date, self._end_date])):
                        self._start_date, self._end_date = value
                    else:
                        print(value)
                        raise(TypeError(f"'{key}' has to be of type '{type([self._start_date, self._end_date])}'."))
                case _:
                    raise KeyError(f"{key} not found in TokenUsagePage.")


    def __delitem__(self, key: str):
            raise RuntimeError("TokenUsagePage cannot delete items in mapping!")


    def __iter__(self):
        yield "date"
        yield "agent_names"
        yield "overview_empty_visible"
        yield "overview_cost_label_text"

    def __len__(self) -> int:
        return 5
