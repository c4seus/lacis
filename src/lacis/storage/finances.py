import sqlite3
from dataclasses import dataclass
from datetime import datetime

from lacis.storage.responses import RESPONSE_SUMMARY_COLUMNS, ResponseSummary, summary_from_row


@dataclass(frozen=True)
class FinancialYear:
    year: int
    revenue: int | None
    net_income: int | None


@dataclass(frozen=True)
class CollectedFinances:
    company_identifier: str
    years: tuple[FinancialYear, ...]


@dataclass(frozen=True)
class CompanyFinances:
    company_identifier: str
    years: tuple[FinancialYear, ...]
    response: ResponseSummary


def replace_finances(
    connection: sqlite3.Connection,
    finances: CollectedFinances,
    response_identifier: int,
    collected_at: datetime,
) -> None:
    connection.execute(
        "DELETE FROM financial_year WHERE company_identifier = ?",
        (finances.company_identifier,),
    )
    connection.execute(
        """
        INSERT INTO company_finances (company_identifier, response_identifier, collected_at)
        VALUES (?, ?, ?)
        ON CONFLICT (company_identifier) DO UPDATE SET
            response_identifier = excluded.response_identifier,
            collected_at = excluded.collected_at
        """,
        (finances.company_identifier, response_identifier, collected_at.isoformat()),
    )
    connection.executemany(
        """
        INSERT INTO financial_year (company_identifier, year, revenue, net_income)
        VALUES (?, ?, ?, ?)
        """,
        [
            (finances.company_identifier, item.year, item.revenue, item.net_income)
            for item in finances.years
        ],
    )


class FinanceStore:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def save(self, finances: CollectedFinances, response: ResponseSummary) -> None:
        with self.connection:
            row = self.connection.execute(
                "SELECT collected_at FROM company_finances WHERE company_identifier = ?",
                (finances.company_identifier,),
            ).fetchone()

            if row is not None and datetime.fromisoformat(row[0]) > response.collected_at:
                return
            replace_finances(self.connection, finances, response.identifier, response.collected_at)

    def finances_of(self, company_identifier: str) -> CompanyFinances | None:
        row = self.connection.execute(
            f"""
            SELECT {RESPONSE_SUMMARY_COLUMNS} FROM response
            WHERE identifier = (
                SELECT response_identifier FROM company_finances WHERE company_identifier = ?
            )
            """,
            (company_identifier,),
        ).fetchone()

        if row is None:
            return None
        years = self.connection.execute(
            """
            SELECT year, revenue, net_income FROM financial_year
            WHERE company_identifier = ? ORDER BY year DESC
            """,
            (company_identifier,),
        ).fetchall()

        return CompanyFinances(
            company_identifier,
            tuple(FinancialYear(*year) for year in years),
            summary_from_row(row),
        )
