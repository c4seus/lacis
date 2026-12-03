from lacis.signals.signal import Severity


def test_severities_have_french_labels() -> None:
    # WHEN
    labels = [severity.label for severity in Severity]

    # THEN
    assert labels == ["Faible", "Moyenne", "Forte"]


def test_severities_are_ranked_from_low_to_high() -> None:
    # WHEN
    ranks = [severity.rank for severity in (Severity.LOW, Severity.MEDIUM, Severity.HIGH)]

    # THEN
    assert ranks == sorted(set(ranks))


def test_a_raised_severity_goes_up_one_step_and_stops_at_high() -> None:
    # WHEN
    raised = [severity.raised for severity in Severity]

    # THEN
    assert raised == [Severity.MEDIUM, Severity.HIGH, Severity.HIGH]
