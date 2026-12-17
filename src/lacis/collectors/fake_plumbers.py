from lacis.collectors.fictional_records import (
    FictionalAddress,
    FictionalCompany,
    FictionalEstablishment,
    FictionalFinancialYear,
    FictionalFreeze,
    FictionalLegalPerson,
    FictionalNaturalPerson,
    FictionalNotice,
    FictionalRegister,
    FictionalScenario,
)

DEMONSTRATION_REGIME = "UE Régime fictif de démonstration - R (UE) 2026/9000"
FIRST_DEMONSTRATION_ACT = f"(UE) 2026/9001 du 12/03/2026 ({DEMONSTRATION_REGIME})"
SECOND_DEMONSTRATION_ACT = f"(UE) 2026/9002 du 15/06/2026 ({DEMONSTRATION_REGIME})"
NATIONAL_DEMONSTRATION_ACT = (
    "Arrêté du 05/09/2025 (Mesure nationale fictive - art L. 562-2 du code monétaire et financier)"
)
TOULOUSE_COURT = "GREFFE DU TRIBUNAL DE COMMERCE DE TOULOUSE"
MARSEILLE_COURT = "GREFFE DU TRIBUNAL DE COMMERCE DE MARSEILLE"

SHARED_ADDRESS = FictionalAddress(
    "12",
    "RUE",
    "DES LILAS",
    "31000",
    "TOULOUSE",
    "31555",
    "Haute-Garonne",
    "76",
    "Occitanie",
    "43.6047",
    "1.4442",
)
HOLDING_ADDRESS = FictionalAddress(
    "5",
    "AVENUE",
    "DU PORT",
    "13002",
    "MARSEILLE",
    "13202",
    "Bouches-du-Rhône",
    "93",
    "Provence-Alpes-Côte d'Azur",
    "43.3086",
    "5.3656",
)
LYON_ADDRESS = FictionalAddress(
    "12",
    "RUE",
    "DES LILAS",
    "69001",
    "LYON",
    "69381",
    "Rhône",
    "84",
    "Auvergne-Rhône-Alpes",
    "45.7676",
    "4.8344",
)

ACME_PLOMBERIE = FictionalCompany(
    siren="111111111",
    name="ACME PLOMBERIE",
    establishments=(FictionalEstablishment("00015", SHARED_ADDRESS, "2022-11-10"),),
    directors=(
        FictionalNaturalPerson("DUPONT", "Jean Pierre", "1980-05", "Président"),
        FictionalLegalPerson("HOLDING DUPONT", "Directeur général", "333333333"),
        FictionalLegalPerson("DUPONT INVEST LTD", "Associé"),
        FictionalNaturalPerson("LEROUX", "Camille", "1988-03", "Associé", diffusible=False),
    ),
    creation_date="2022-11-10",
    finances=(
        FictionalFinancialYear(2024, 412000, 18500),
        FictionalFinancialYear(2023, 236000, 4200),
    ),
)
DUPONT_SERVICES = FictionalCompany(
    siren="222222222",
    name="DUPONT SERVICES",
    establishments=(
        FictionalEstablishment("00015", SHARED_ADDRESS, "2019-04-02", closing_date="2023-01-15"),
    ),
    directors=(FictionalNaturalPerson("Dupont", "Jean", "1980-05", "Président"),),
    creation_date="2019-04-02",
    closing_date="2023-01-15",
    finances=(
        FictionalFinancialYear(2021, 98000, -36000),
        FictionalFinancialYear(2020, 254000, -8100),
        FictionalFinancialYear(2019, 171000, -2300),
    ),
)
HOLDING_DUPONT = FictionalCompany(
    siren="333333333",
    name="HOLDING DUPONT",
    establishments=(
        FictionalEstablishment("00015", HOLDING_ADDRESS, "2018-09-03", activity="70.10Z"),
    ),
    directors=(FictionalNaturalPerson("DUPONT", "Jean", "1980-05", "Président"),),
    creation_date="2018-09-03",
    activity="70.10Z",
    activity_section="M",
    finances=(FictionalFinancialYear(2024, 60000, None),),
)
AUTRE_SOCIETE = FictionalCompany(
    siren="444444444",
    name="AUTRE SOCIETE",
    establishments=(
        FictionalEstablishment("00015", HOLDING_ADDRESS, "2017-06-12", activity="47.11B"),
    ),
    directors=(FictionalNaturalPerson("DUPONT", "Marie", "1975-02", "Gérante"),),
    creation_date="2017-06-12",
    activity="47.11B",
    activity_section="G",
    legal_form="5499",
)
LILAS_BOULANGERIE = FictionalCompany(
    siren="555555555",
    name="LILAS BOULANGERIE",
    establishments=(
        FictionalEstablishment("00015", LYON_ADDRESS, "2025-04-14", activity="10.71C"),
    ),
    directors=(FictionalNaturalPerson("MARTIN", "Paul", "1990-01", "Gérant"),),
    creation_date="2025-04-14",
    activity="10.71C",
    activity_section="C",
    legal_form="5499",
)
DUPONT_RENOVATION = FictionalCompany(
    siren="666666666",
    name="DUPONT RENOVATION",
    establishments=(
        FictionalEstablishment("00015", HOLDING_ADDRESS, "2023-02-20", activity="43.39Z"),
    ),
    directors=(FictionalNaturalPerson("DUPONT", "Jean Marc", "1980-05", "Gérant"),),
    creation_date="2023-02-20",
    activity="43.39Z",
    legal_form="5499",
)
LONDON_ADDRESS = FictionalAddress(
    "10",
    "",
    "KING STREET",
    "",
    "LONDRES",
    "",
    "",
    "",
    "",
    "",
    "",
    country="ROYAUME-UNI",
    country_code="99132",
)
THAMES_TRADING = FictionalCompany(
    siren="121212121",
    name="THAMES TRADING LIMITED",
    establishments=(
        FictionalEstablishment("00015", LONDON_ADDRESS, "2021-06-01", activity="46.74A"),
        FictionalEstablishment("00023", HOLDING_ADDRESS, "2021-09-01", activity="46.74A"),
    ),
    directors=(FictionalLegalPerson("DUPONT INVEST LTD", "Directeur"),),
    creation_date="2021-06-01",
    activity="46.74A",
    activity_section="G",
    legal_form="3120",
)
HIDDEN_PLUMBER = FictionalCompany(
    siren="999999999",
    name="BLANC Hugo",
    establishments=(FictionalEstablishment("00015", SHARED_ADDRESS, "2023-03-01"),),
    directors=(FictionalNaturalPerson("BLANC", "Hugo", "1992-07", "Entrepreneur"),),
    creation_date="2023-03-01",
    legal_form="1000",
    diffusible=False,
)

FAKE_PLUMBERS_NOTICES = (
    FictionalNotice(
        "B202500010001",
        ACME_PLOMBERIE,
        "modification",
        "Modifications diverses",
        "2025-02-03",
        TOULOUSE_COURT,
        {
            "modificationsgenerales": {
                "descriptif": (
                    "Modification survenue sur l'administration. "
                    "Directeur général : HOLDING DUPONT"
                )
            }
        },
    ),
    FictionalNotice(
        "C202400020002",
        ACME_PLOMBERIE,
        "dpc",
        "Dépôts des comptes",
        "2024-07-12",
        TOULOUSE_COURT,
        {"depot": {"typeDepot": "Comptes annuels et rapports", "dateCloture": "2023-12-31"}},
    ),
    FictionalNotice(
        "A202200010003",
        ACME_PLOMBERIE,
        "immatriculation",
        "Immatriculations",
        "2022-11-24",
        TOULOUSE_COURT,
        {"acte": {"descriptif": "Société par actions simplifiée. Plomberie, chauffage."}},
    ),
    FictionalNotice(
        "B202300030001",
        DUPONT_SERVICES,
        "radiation",
        "Radiations",
        "2023-01-20",
        TOULOUSE_COURT,
        {"radiationaurcs": {"radiationPM": "Radiation du registre du commerce et des sociétés"}},
    ),
    FictionalNotice(
        "A202200030002",
        DUPONT_SERVICES,
        "collective",
        "Procédures collectives",
        "2022-12-05",
        TOULOUSE_COURT,
        {
            "jugement": {
                "type": "initial",
                "famille": "Jugement de clôture",
                "nature": "Jugement de clôture pour insuffisance d'actif",
                "date": "2022-11-28",
                "complementJugement": "Jugement prononçant la clôture de la procédure.",
            }
        },
    ),
    FictionalNotice(
        "A202200030003",
        DUPONT_SERVICES,
        "collective",
        "Procédures collectives",
        "2022-06-14",
        TOULOUSE_COURT,
        {
            "jugement": {
                "type": "initial",
                "famille": "Jugement d'ouverture",
                "nature": "Jugement d'ouverture de liquidation judiciaire",
                "date": "2022-06-07",
            }
        },
    ),
    FictionalNotice(
        "B202500040001",
        HOLDING_DUPONT,
        "modification",
        "Modifications diverses",
        "2025-09-18",
        MARSEILLE_COURT,
        {
            "modificationsgenerales": {
                "descriptif": (
                    "Transfert du siège social au 1 rue de la Loi, 1000 Bruxelles (Belgique) "
                    "à compter du 1er septembre 2025."
                )
            }
        },
    ),
)

FAKE_PLUMBERS_SCENARIO = FictionalScenario(
    companies=(
        ACME_PLOMBERIE,
        DUPONT_SERVICES,
        HOLDING_DUPONT,
        AUTRE_SOCIETE,
        LILAS_BOULANGERIE,
        DUPONT_RENOVATION,
        THAMES_TRADING,
        HIDDEN_PLUMBER,
    ),
    notices=FAKE_PLUMBERS_NOTICES,
    asset_freezes=FictionalRegister(
        "2026-11-28T10:15:00",
        (
            FictionalFreeze(
                90001,
                "Personne physique",
                "VOLKOV-FICTIF",
                "Ivan",
                birth_dates=("1968-04-02",),
                nationalities=("RUSSIE",),
                legal_bases=(FIRST_DEMONSTRATION_ACT,),
            ),
            FictionalFreeze(
                90002,
                "Personne morale",
                "COMPAGNIE MARITIME IMAGINAIRE",
                legal_bases=(FIRST_DEMONSTRATION_ACT,),
            ),
            FictionalFreeze(
                90003, "Navire", "ÉTOILE DU NORD FICTIVE", legal_bases=(FIRST_DEMONSTRATION_ACT,)
            ),
            FictionalFreeze(
                90004,
                "Personne physique",
                "DUPONT",
                "Marie",
                birth_dates=("1975-02-14",),
                nationalities=("FRANCE",),
                legal_bases=(SECOND_DEMONSTRATION_ACT,),
            ),
            FictionalFreeze(
                90005,
                "Personne physique",
                "MARTIN",
                "Paul",
                birth_dates=("1961-07-30",),
                nationalities=("BELGIQUE",),
                legal_bases=(FIRST_DEMONSTRATION_ACT,),
            ),
            FictionalFreeze(
                90006,
                "Personne morale",
                "AUTRE SOCIETE",
                identifications=(("Numéro d'immatriculation (SIREN)", "444 444 444"),),
                legal_bases=(SECOND_DEMONSTRATION_ACT,),
            ),
            FictionalFreeze(
                90007,
                "Personne morale",
                "DUPONT INVEST LTD",
                legal_bases=(NATIONAL_DEMONSTRATION_ACT,),
            ),
        ),
    ),
)
