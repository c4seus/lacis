from lacis.ui.export_dialog import ExportOffer, ExportRequest


class ExportAnswers:
    def __init__(self, request: ExportRequest | None) -> None:
        self.request = request
        self.offers: list[ExportOffer] = []

    def __call__(self, offer: ExportOffer) -> ExportRequest | None:
        self.offers.append(offer)

        return self.request
