import json
from datetime import UTC, datetime
from pathlib import Path

from lacis.collectors.endpoints import REGISTER_FILE_URL
from lacis.collectors.fictional_records import FictionalFreeze
from lacis.storage.asset_freezes import AssetFreezeStore, open_asset_freezes
from lacis.storage.responses import CollectedResponse, ResponseSource, ResponseStore

PUBLISHED_AT = datetime(2026, 11, 28, 10, 15, tzinfo=UTC)
DOWNLOADED_AT = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
FICTIONAL_ACT = "(UE) 2026/9001 du 12/03/2026 (UE Régime fictif - R (UE) 2026/9000)"


def listed_person(
    identifier: int, last_name: str, first_names: str, birth_date: str = "1980-05-14"
) -> FictionalFreeze:
    return FictionalFreeze(
        identifier,
        "Personne physique",
        last_name,
        first_names,
        birth_dates=(birth_date,),
        nationalities=("FRANCE",),
        legal_bases=(FICTIONAL_ACT,),
    )


def listed_company(identifier: int, name: str, siren: str = "") -> FictionalFreeze:
    return FictionalFreeze(
        identifier,
        "Personne morale",
        name,
        identifications=(("Numéro SIREN", siren),) if siren else (),
        legal_bases=(FICTIONAL_ACT,),
    )


def kept_register(path: Path, *freezes: FictionalFreeze) -> Path:
    records = [freeze.record() for freeze in freezes]
    body = json.dumps(
        {
            "Publications": {
                "DatePublication": PUBLISHED_AT.isoformat(),
                "PublicationDetail": records,
            }
        }
    ).encode()

    with open_asset_freezes(path) as connection:
        response = ResponseStore(connection).save(
            CollectedResponse(ResponseSource.ASSET_FREEZES, REGISTER_FILE_URL, body, DOWNLOADED_AT)
        )
        AssetFreezeStore(connection).keep(PUBLISHED_AT, records, response)

    return path
