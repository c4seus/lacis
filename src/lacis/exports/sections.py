from enum import StrEnum


class ReportSection(StrEnum):
    SUMMARY = "summary"
    METHOD = "method"
    FINDINGS = "findings"
    SIGNALS = "signals"
    NOTES = "notes"
    EVIDENCE = "evidence"


ALL_REPORT_SECTIONS = frozenset(ReportSection)
