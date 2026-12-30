from dataclasses import dataclass


@dataclass(frozen=True)
class Page:
    name: str
    index: int
    count: int
    size: int
    sha: bytes
    payload: bytes

    @property
    def key(self):
        return self.name, self.count, self.size, self.sha
