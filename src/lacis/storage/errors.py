class InvestigationError(Exception):
    pass


class InvalidInvestigationNameError(InvestigationError):
    pass


class InvalidInvestigationQuestionError(InvestigationError):
    pass


class InvestigationAlreadyExistsError(InvestigationError):
    def __init__(self, name: str) -> None:
        super().__init__(f"Une enquête nommée «\u00a0{name}\u00a0» existe déjà.")
        self.name = name


class InvestigationNotFoundError(InvestigationError):
    def __init__(self, name: str) -> None:
        super().__init__(f"L'enquête «\u00a0{name}\u00a0» est introuvable.")
        self.name = name


class InvestigationNotTrashedError(InvestigationError):
    def __init__(self, name: str) -> None:
        super().__init__(f"Impossible de placer l'enquête «\u00a0{name}\u00a0» dans la corbeille.")
        self.name = name


class NewerInvestigationError(InvestigationError):
    def __init__(self, name: str, version: int, supported_version: int) -> None:
        super().__init__(
            f"L'enquête «\u00a0{name}\u00a0» a été enregistrée par une version plus récente "
            f"de Lacis (format {version}, alors que cette version lit jusqu'au format "
            f"{supported_version}). Mettez Lacis à jour pour l'ouvrir."
        )
        self.name = name
        self.version = version
        self.supported_version = supported_version


class TamperedResponseError(InvestigationError):
    def __init__(
        self, identifier: int, expected_fingerprint: str, actual_fingerprint: str
    ) -> None:
        super().__init__(
            f"La réponse n\u00a0{identifier} a été modifiée depuis sa collecte\u00a0: "
            "son contenu ne correspond plus à l'empreinte enregistrée."
        )
        self.identifier = identifier
        self.expected_fingerprint = expected_fingerprint
        self.actual_fingerprint = actual_fingerprint
