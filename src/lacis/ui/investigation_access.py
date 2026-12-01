from collections.abc import Callable
from enum import Enum
from typing import Literal, Protocol

from lacis.storage.investigations import OpenInvestigation


class Failure(Enum):
    FAILED = "failed"


FAILED = Failure.FAILED


class InvestigationAccess(Protocol):
    def __call__[T](
        self, action: Callable[[OpenInvestigation], T]
    ) -> T | Literal[Failure.FAILED]: ...
