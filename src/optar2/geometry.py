"""Physical units from the FF3-64X paper, p. 4. Coordinates are (x, y).
A print dot is one step of the printer raster. Arrays use [row, column].
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Cell:
    width_dots: int
    height_dots: int

    def __post_init__(self):
        if min(self.width_dots, self.height_dots) <= 0:
            raise ValueError("Invalid cell dimensions")


@dataclass(frozen=True)
class Tile:
    columns: int
    rows: int
    cell: Cell

    @property
    def cell_count(self):
        return self.columns * self.rows

    @property
    def width_dots(self):
        return self.columns * self.cell.width_dots

    @property
    def height_dots(self):
        return self.rows * self.cell.height_dots


@dataclass(frozen=True)
class Field:
    columns: int
    rows: int
    tile: Tile

    @property
    def width_dots(self):
        return self.columns * self.tile.width_dots

    @property
    def height_dots(self):
        return self.rows * self.tile.height_dots


@dataclass(frozen=True)
class Sheet:
    width_dots: int
    height_dots: int
    dpi: int
    paper_mm: tuple[float, float]
    origin_dots: tuple[int, int]
    columns: int
    rows: int
    field: Field

    def __post_init__(self):
        f = self.field
        x, y = self.origin_dots
        if (
            min(
                self.dpi,
                *self.paper_mm,
                self.columns,
                self.rows,
                f.columns,
                f.rows,
                f.tile.columns,
                f.tile.rows,
            )
            <= 0
            or min(x, y) < 0
            or x + self.columns * f.width_dots > self.width_dots
            or y + self.rows * f.height_dots > self.height_dots
        ):
            raise ValueError("Invalid sheet dimensions or grid outside paper")
