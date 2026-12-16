COMPANY_REGISTER_HOST = "recherche-entreprises.api.gouv.fr"
COMPANY_SEARCH_PATH = "/search"
COMPANY_SEARCH_URL = f"https://{COMPANY_REGISTER_HOST}{COMPANY_SEARCH_PATH}"
MAXIMUM_COMPANIES_PER_PAGE = 25

BODACC_HOST = "bodacc-datadila.opendatasoft.com"
BODACC_RECORDS_PATH = "/api/explore/v2.1/catalog/datasets/annonces-commerciales/records"
BODACC_RECORDS_URL = f"https://{BODACC_HOST}{BODACC_RECORDS_PATH}"
MAXIMUM_NOTICES_PER_PAGE = 100

ASSET_FREEZES_HOST = "gels-avoirs.dgtresor.gouv.fr"
PUBLICATION_DATE_PATH = "/ApiPublic/api/v1/publication/derniere-publication-date"
PUBLICATION_DATE_URL = f"https://{ASSET_FREEZES_HOST}{PUBLICATION_DATE_PATH}"
REGISTER_FILE_PATH = "/ApiPublic/api/v1/publication/derniere-publication-fichier-json"
REGISTER_FILE_URL = f"https://{ASSET_FREEZES_HOST}{REGISTER_FILE_PATH}"
FROZEN_RECORD_URL = f"https://{ASSET_FREEZES_HOST}/Gels/RegistreDetail?idRegistre={{identifier}}"
