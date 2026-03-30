"""Panel / tracker table placement along row lines."""

import math
from typing import List, Optional, Tuple

try:
    from shapely.geometry import Polygon, LineString, MultiLineString, MultiPolygon
    from shapely.geometry.base import BaseGeometry
except ImportError as exc:
    raise ImportError("shapely is required. Install it with: pip install shapely") from exc


def _direction_vectors(azimuth_deg: float) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Return (row_dir, pitch_dir) unit vectors for a given solar-azimuth.

    Azimuth is measured clockwise from North (0° = North, 90° = East,
    180° = South).  For south-facing panels (azimuth=180°) rows run
    East–West and the pitch direction points North.

    row_dir  : unit vector along the row (East–West for 180°).
    pitch_dir: unit vector perpendicular to the row in the direction the
               panel faces (South→North for south-facing panels, i.e. the
               direction we step between rows).
    """
    az = math.radians(azimuth_deg)
    # The panel faces azimuth_deg from North.
    # Row direction is perpendicular to that, pointing "across" the row.
    row_dx = math.cos(az)   # East component of row direction
    row_dy = -math.sin(az)  # North component of row direction  (y = North in projected)

    # Pitch direction: the "away from sun" / row-stepping direction
    # For south-facing (az=π): pitch points from S to N  → (0, +1)
    pitch_dx = math.sin(az)
    pitch_dy = math.cos(az)

    return (row_dx, row_dy), (pitch_dx, pitch_dy)


def _make_table_polygon(
    start: Tuple[float, float],
    row_dx: float,
    row_dy: float,
    pitch_dx: float,
    pitch_dy: float,
    table_length: float,
    table_depth: float,
) -> Polygon:
    """Build a rectangular Polygon for one tracker table.

    The rectangle starts at *start*, extends *table_length* in the row
    direction and *table_depth* in the pitch direction (toward the sun).
    """
    sx, sy = start
    corners = [
        (sx, sy),
        (sx + row_dx * table_length,  sy + row_dy * table_length),
        (
            sx + row_dx * table_length + pitch_dx * table_depth,
            sy + row_dy * table_length + pitch_dy * table_depth,
        ),
        (sx + pitch_dx * table_depth, sy + pitch_dy * table_depth),
    ]
    return Polygon(corners)


def _walk_line(
    line: LineString,
    row_dx: float,
    row_dy: float,
    pitch_dx: float,
    pitch_dy: float,
    table_length: float,
    table_depth: float,
    table_gap: float,
    buildable,
) -> List[Polygon]:
    """Place tables along a single LineString, returning only fully-contained ones."""
    tables: List[Polygon] = []
    length = line.length
    if length < table_length:
        return tables

    coords = list(line.coords)
    # Walk along the line using interpolation
    cursor = 0.0
    step = table_length + table_gap

    while cursor + table_length <= length + 1e-6:
        pt = line.interpolate(cursor)
        table = _make_table_polygon(
            (pt.x, pt.y),
            row_dx, row_dy,
            pitch_dx, pitch_dy,
            table_length, table_depth,
        )
        # Only keep tables that are FULLY inside the buildable area
        if table.within(buildable):
            tables.append(table)
        cursor += step

    return tables


class PanelPlacer:
    """Places tracker tables along row lines within a buildable polygon."""

    def __init__(self, params: dict, row_pitch: float):
        self.params = params
        self.row_pitch = row_pitch
        self._row_dir, self._pitch_dir = _direction_vectors(params["azimuth_deg"])

    def _table_dimensions(self) -> Tuple[float, float]:
        """Return (table_length_across_row, table_depth_along_pitch)."""
        orientation = self.params["orientation"]
        panel_w = self.params["panel_width"]
        panel_h = self.params["panel_height"]
        modules_per_string = self.params["modules_per_string"]
        strings_per_table = self.params["strings_per_table"]
        inrow_gap = self.params["inrow_gap"]

        if orientation == "portrait":
            # Short side (width) across row, long side (height) along pitch
            panel_across = panel_w
            panel_along = panel_h
        else:
            # Landscape: long side across row
            panel_across = panel_h
            panel_along = panel_w

        modules_per_table = modules_per_string * strings_per_table
        table_length = (
            modules_per_table * panel_across
            + (modules_per_table - 1) * inrow_gap
        )
        table_depth = panel_along  # full slope length

        return table_length, table_depth

    def place_tables(
        self,
        row_lines: list,
        buildable,
    ) -> List[Polygon]:
        """Place tables on all row lines; return list of fully-contained table Polygons."""
        table_length, table_depth = self._table_dimensions()
        table_gap = self.params["table_gap"]
        row_dx, row_dy = self._row_dir
        pitch_dx, pitch_dy = self._pitch_dir

        all_tables: List[Polygon] = []

        for row_line in row_lines:
            if row_line is None or row_line.is_empty:
                continue
            geom_type = row_line.geom_type
            if geom_type == "LineString":
                sub_lines = [row_line]
            elif geom_type == "MultiLineString":
                sub_lines = list(row_line.geoms)
            else:
                continue

            for sub_line in sub_lines:
                tables = _walk_line(
                    sub_line,
                    row_dx, row_dy,
                    pitch_dx, pitch_dy,
                    table_length, table_depth,
                    table_gap,
                    buildable,
                )
                all_tables.extend(tables)

        return all_tables

    def generate_panel_footprints(
        self,
        table_geoms: List[Polygon],
        azimuth_deg: float,
    ) -> List[Polygon]:
        """Subdivide each table into individual panel rectangles.

        WARNING: Can produce very large numbers of polygons for utility-scale sites.
        Only call when the user explicitly requests individual panel footprints.
        """
        orientation = self.params["orientation"]
        panel_w = self.params["panel_width"]
        panel_h = self.params["panel_height"]
        modules_per_string = self.params["modules_per_string"]
        strings_per_table = self.params["strings_per_table"]
        inrow_gap = self.params["inrow_gap"]

        if orientation == "portrait":
            panel_across = panel_w
            panel_along = panel_h
        else:
            panel_across = panel_h
            panel_along = panel_w

        row_dx, row_dy = self._row_dir
        pitch_dx, pitch_dy = self._pitch_dir

        panels: List[Polygon] = []
        for table in table_geoms:
            # Table origin = first coordinate
            ox, oy = list(table.exterior.coords)[0]
            for s in range(strings_per_table):
                pitch_offset = s * panel_along
                for m in range(modules_per_string):
                    row_offset = m * (panel_across + inrow_gap)
                    start = (
                        ox + row_dx * row_offset + pitch_dx * pitch_offset,
                        oy + row_dy * row_offset + pitch_dy * pitch_offset,
                    )
                    panel = _make_table_polygon(
                        start,
                        row_dx, row_dy,
                        pitch_dx, pitch_dy,
                        panel_across,
                        panel_along,
                    )
                    panels.append(panel)

        return panels
