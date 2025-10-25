from __future__ import annotations

"""Generic connection pool (skeleton)."""


class ConnectionPool:
    def __init__(self, maxsize: int = 10) -> None:
        self._maxsize = maxsize

