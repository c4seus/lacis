from enum import StrEnum

from lacis.storage.comparison_keys import normalise_text

COUNTRIES_OF_NATIONALITIES = {
    "Afghane": ("AFGHANISTAN",),
    "Algérienne": ("ALGÉRIE",),
    "Allemande": ("ALLEMAGNE",),
    "Américaine": ("ÉTATS-UNIS",),
    "Arménienne": ("ARMÉNIE",),
    "Australienne": ("AUSTRALIE",),
    "Belge": ("BELGIQUE",),
    "Biélorusse": ("BIÉLORUSSIE",),
    "Birmane": ("BIRMANIE/MYANMAR",),
    "Bosnienne": ("BOSNIE-HERZÉGOVINE",),
    "Britannique": ("ROYAUME-UNI",),
    "Burkinabée": ("BURKINA FASO",),
    "Burundaise": ("BURUNDI",),
    "Canadienne": ("CANADA",),
    "Centrafricaine": ("RÉPUBLIQUE CENTRAFRICAINE",),
    "Chinoise": ("CHINE",),
    "Chypriote": ("CHYPRE",),
    "Congolaise": ("CONGO", "RÉPUBLIQUE DÉMOCRATIQUE DU CONGO"),
    "Croate": ("CROATIE",),
    "Cubaine": ("CUBA",),
    "Égyptienne": ("ÉGYPTE",),
    "Érythréenne": ("ÉRYTHRÉE",),
    "Espagnole": ("ESPAGNE",),
    "Éthiopienne": ("ÉTHIOPIE",),
    "Finlandaise": ("FINLANDE",),
    "Française": ("FRANCE",),
    "Géorgienne": ("GÉORGIE",),
    "Haïtienne": ("HAÏTI",),
    "Indienne": ("INDE",),
    "Indonésienne": ("INDONÉSIE",),
    "Irakienne": ("IRAK",),
    "Iranienne": ("IRAN",),
    "Israélienne": ("ISRAËL",),
    "Italienne": ("ITALIE",),
    "Jordanienne": ("JORDANIE",),
    "Koweïtienne": ("KOWEÏT",),
    "Libanaise": ("LIBAN",),
    "Libyenne": ("LIBYE",),
    "Luxembourgeoise": ("LUXEMBOURG",),
    "Malaisienne": ("MALAISIE",),
    "Malienne": ("MALI",),
    "Maltaise": ("MALTE",),
    "Marocaine": ("MAROC",),
    "Mauritanienne": ("MAURITANIE",),
    "Moldave": ("MOLDAVIE",),
    "Mozambicaine": ("MOZAMBIQUE",),
    "Néerlandaise": ("PAYS-BAS",),
    "Nicaraguayenne": ("NICARAGUA",),
    "Nigériane": ("NIGÉRIA",),
    "Nord-coréenne": ("CORÉE DU NORD",),
    "Norvégienne": ("NORVÈGE",),
    "Ougandaise": ("OUGANDA",),
    "Ouzbèke": ("OUZBÉKISTAN",),
    "Pakistanaise": ("PAKISTAN",),
    "Palestinienne": ("TERRITOIRES PALESTINIENS",),
    "Philippine": ("PHILIPPINES",),
    "Portugaise": ("PORTUGAL",),
    "Qatarienne": ("QATAR",),
    "Roumaine": ("ROUMANIE",),
    "Russe": ("RUSSIE",),
    "Rwandaise": ("RWANDA",),
    "Saoudienne": ("ARABIE SAOUDITE",),
    "Sénégalaise": ("SÉNÉGAL",),
    "Serbe": ("SERBIE",),
    "Slovaque": ("SLOVAQUIE",),
    "Somalienne": ("SOMALIE",),
    "Soudanaise": ("SOUDAN",),
    "Sud-soudanaise": ("SOUDAN DU SUD",),
    "Suédoise": ("SUÈDE",),
    "Suisse": ("SUISSE",),
    "Syrienne": ("SYRIE",),
    "Tadjike": ("TADJIKISTAN",),
    "Tanzanienne": ("TANZANIE",),
    "Tchadienne": ("TCHAD",),
    "Tunisienne": ("TUNISIE",),
    "Turc": ("TURQUIE",),
    "Turque": ("TURQUIE",),
    "Ukrainienne": ("UKRAINE",),
    "Vénézuélienne": ("VENEZUELA",),
    "Yéménite": ("YÉMEN",),
}
MASCULINE_ENDINGS = ("E", "NE")
COUNTRIES = {
    normalise_text(nationality): frozenset(normalise_text(country) for country in countries)
    for nationality, countries in COUNTRIES_OF_NATIONALITIES.items()
}
KNOWN_COUNTRIES = frozenset(country for countries in COUNTRIES.values() for country in countries)


class NationalityAgreement(StrEnum):
    SAME = "same"
    DIFFERENT = "different"
    UNKNOWN = "unknown"


def countries_of(nationality: str) -> frozenset[str]:
    key = normalise_text(nationality)

    if key in KNOWN_COUNTRIES:
        return frozenset({key})

    for ending in ("", *MASCULINE_ENDINGS):
        if f"{key}{ending}" in COUNTRIES:
            return COUNTRIES[f"{key}{ending}"]

    return frozenset()


def nationality_agreement(nationality: str, countries: tuple[str, ...]) -> NationalityAgreement:
    own = countries_of(nationality)
    listed = {normalise_text(country) for country in countries}

    if own & listed:
        return NationalityAgreement.SAME

    if own and listed and listed <= KNOWN_COUNTRIES:
        return NationalityAgreement.DIFFERENT

    return NationalityAgreement.UNKNOWN
