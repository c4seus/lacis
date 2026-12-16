from enum import StrEnum


class ReportSection(StrEnum):
    SUMMARY = "summary"
    METHOD = "method"
    FINDINGS = "findings"
    FINANCES = "finances"
    ASSET_FREEZES = "asset_freezes"
    SIGNALS = "signals"
    NOTES = "notes"
    EVIDENCE = "evidence"


ALL_REPORT_SECTIONS = frozenset(ReportSection)
