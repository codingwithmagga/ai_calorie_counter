"""Attribution for imported food data, shown in the app.

The BLS licence (CC BY 4.0, checked on the download page and in the DOI record
on 2026-12-05) requires naming the Max Rubner-Institut as publisher and
indicating changes. Texts are German because the app shows them as they are.
"""

from pydantic import BaseModel


class DataSource(BaseModel):
    source: str
    title: str
    attribution: str
    changes: str
    licence: str
    licence_url: str
    url: str


BLS = DataSource(
    source="bls",
    title="Bundeslebensmittelschlüssel (BLS) 4.0",
    attribution=(
        "Max Rubner-Institut (2025): Bundeslebensmittelschlüssel (BLS), "
        "Version 4.0 — Deutsche Nährstoffdatenbank. Karlsruhe. "
        "DOI: 10.25826/Data20251217-134202-0"
    ),
    changes=(
        "Auszug: Energie und ausgewählte Nährstoffe. Spurenwerte und Werte unter "
        "der Nachweis- oder Bestimmungsgrenze werden als 0 angezeigt."
    ),
    licence="CC BY 4.0",
    licence_url="https://creativecommons.org/licenses/by/4.0/deed.de",
    url="https://doi.org/10.25826/Data20251217-134202-0",
)

DATA_SOURCES: list[DataSource] = [BLS]
