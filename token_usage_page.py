"""Page for exploring recorded AI token usage."""

import sqlite3
from collections.abc import Mapping
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from typing import Any, override

from nicegui import ui

import pages

TOKEN_TRACKER_DB = Path("token_tracker.db")


class TokenUsagePage(pages.Page, Mapping[str, Any]):
    """Display token usage totals and cumulative usage per agent."""

    _start_date: str
    _end_date: str
    _overview_empty_visible: bool
    _agent_names: list[str]
    _agent_charts: list["_AgentChart"]
    _agent_empty_labels: list["_AgentEmptyLabel"]

    def _nav_list_setter(self, val: None) -> None:
        self._nav_list = [pages.Pages.HOME, pages.Pages.TOKEN_TRACKER]


    __overview_options: dict[str, Any]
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
        self._overview_options = {}
        self._overview_empty_visible = False
        self._agent_names = self._load_agent_names()
        self._agent_charts = []
        self._agent_empty_labels = []
        today = date.today()

        with pages.MainCard(), ui.column().classes("w-full"):
            ui.markdown("KI-Nutzung")
            ui.label("Zeitraum für alle Tabs").classes("text-h6")
            with ui.row().classes("w-full items-end gap-4"):
                ui.input(label="Von", 
                         value=(today - timedelta(days=29)).isoformat()
                ).props('type="date"').bind_value(self, "_start_date")
                ui.input(
                    label="Bis",
                    value=today.isoformat(),
                ).props('type="date"').bind_value(self, "_end_date")
                ui.button("Anwenden", on_click=self._apply_window)

            with ui.tabs().classes("w-full") as tabs:
                ui.tab("overview", label="Übersicht")
                agent_tab_keys = {
                    f"agent_{index}": name
                    for index, name in enumerate(self._agent_names)
                }
                for tab_key, agent_name in agent_tab_keys.items():
                    ui.tab(tab_key, label=agent_name)

            with ui.tab_panels(tabs, value="overview").classes("w-full"):
                with ui.tab_panel("overview"):
                    ui.label("Keine Aufrufe im gewählten Zeitraum.").bind_visibility(self, "overview_empty_visible")
                    self._overview_chart()

                for tab_key, agent_name in agent_tab_keys.items():
                    with ui.tab_panel(tab_key):
                        self._agent_empty_labels.append(self._AgentEmptyLabel(self))
                        self._agent_charts.append(self._AgentChart(agent_name))

        self._apply_window()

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


    @ui.refreshable_method
    def _overview_chart(self) -> None:
        ui.echart(self._overview_options).classes("w-full h-96")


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

        _id: int
        visible: bool

        def __init__(self, token_usage_page: "TokenUsagePage") -> None:
            self._id = TokenUsagePage._AgentEmptyLabel.__id_counter
            TokenUsagePage._AgentEmptyLabel.__id_counter += 1
            ui.label("Keine Aufrufe im gewählten Zeitraum.").bind_visibility(token_usage_page, f"agent_empty_visible_{self._id}")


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

        for agent_chart, agent_empty_label in zip(self._agent_charts, self._agent_empty_labels):
            daily_usage = self._load_daily_usage(agent_chart.agent_name, start_date, end_date)
            agent_chart.refresh(start_date, end_date, daily_usage)
            agent_empty_label.visible = not daily_usage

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
        if key == "start_date":
            return self._start_date
        elif key == "end_date":
            return self._end_date
        elif key == "agent_names":
            return self._agent_names
        elif key == "overview_empty_visible":
            return self._overview_empty_visible
        elif key.startswith("agent_empty_visible_"):
            try:
                index = int(key.split("_")[-1])
                return self._agent_empty_labels[index].visible
            except (ValueError, IndexError):
                raise KeyError(f"{key} not found in TokenUsagePage.")
        else:
            raise KeyError(f"{key} not found in TokenUsagePage.")


    def __iter__(self):
        yield "start_date"
        yield "end_date"
        yield "agent_names"
        yield "overview_empty_visible"

    def __len__(self) -> int:
        return 4
