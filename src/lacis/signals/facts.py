from datetime import date

from lacis.storage.entities import Entity

FIRST_PLURAL = 2
UNPUBLISHED_AMOUNT_TEXT = "Non publié"
THOUSANDS_SEPARATOR = "\u202f"
MINUS_SIGN = "\u2212"


def parsed_date(value: object) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def french_date(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def counted(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count < FIRST_PLURAL else plural}"


def written_amount(amount: int | None) -> str:
    if amount is None:
        return UNPUBLISHED_AMOUNT_TEXT
    digits = f"{abs(amount):,}".replace(",", THOUSANDS_SEPARATOR)
    sign = MINUS_SIGN if amount < 0 else ""

    return f"{sign}{digits}\u00a0€"


def written_share(share: float) -> str:
    return f"{round(share * 100)}\u00a0%"


def creation_date(company: Entity) -> date | None:
    return parsed_date(company.attributes.get("creation_date"))


def activity(company: Entity) -> str | None:
    value = company.attributes.get("activity")

    return str(value) if value else None


def legal_form(company: Entity) -> str | None:
    value = company.attributes.get("legal_form")

    return str(value) if value else None
