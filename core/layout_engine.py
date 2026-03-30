"""Core layout engine: buildable area computation, row generation, and table placement."""

import math
from typing import List, Optional, Tuple

try:
    import numpy as np
    from shapely.geometry import Polygon, MultiPolygon, LineString, MultiLineString, box
    from shapely.affinity import rotate
    from shapely.ops import unary_union
    from shapely.validation import make_valid
except ImportError as exc:
    raise ImportError(
        "shapely and numpy are required. Install them with: pip install shapely numpy"
    ) from exc

from .panel_placer import PanelPlacer
from .statistics import compute_statistics


class LayoutEngine:
    """Generates a solar PV table layout within a buildable area polygon.

    Parameters
    ----------
    params : dict
        Flat dictionary of all user-supplied parameters (see dock_widget.py
        ``_collect_params`` for keys and types).
    site_shapely : Polygon | MultiPolygon
        The buildable area in projected (metre) coordinates.  This is the
        already-reprojected geometry passed in from the QGIS layer.
    """

    def __init__(self, params: dict, site_shapely):
        self.params = params
        self.site = site_shapely

    # ------------------------------------------------------------------
    # Public entry point
    # ------------------------------------------------------------------

    def run(self) -> dict:
        """Execute the full layout pipeline.

        Returns
        -------
        dict with keys:
            buildable        : Shapely Polygon/MultiPolygon
            row_lines        : list[LineString | MultiLineString]
            table_geometries : list[Polygon]
            panel_geometries : list[Polygon] or None
            stats            : dict (from statistics.compute_statistics)
        """
        buildable = self._compute_buildable_area()
        row_pitch = self._compute_row_pitch()
        placer = PanelPlacer(self.params, row_pitch)
        row_lines = self._generate_row_lines(buildable, row_pitch)
        table_geoms = placer.place_tables(row_lines, buildable)

        panel_geoms = None
        if self.params.get("output_panels", False):
            panel_geoms = placer.generate_panel_footprints(
                table_geoms, self.params["azimuth_deg"]
            )

        stats = compute_statistics(
            buildable_area_m2=buildable.area,
            table_count=len(table_geoms),
            modules_per_string=self.params["modules_per_string"],
            strings_per_table=self.params["strings_per_table"],
            panel_power_wp=self.params["panel_power_wp"],
            panel_width_m=self.params["panel_width"],
            panel_height_m=self.params["panel_height"],
            dc_ac_ratio=self.params["dc_ac_ratio"],
            row_count=len(row_lines),
        )

        return {
            "buildable": buildable,
            "row_lines": row_lines,
            "table_geometries": table_geoms,
            "panel_geometries": panel_geoms,
            "stats": stats,
        }

    # ------------------------------------------------------------------
    # Step 1 – buildable area
    # ------------------------------------------------------------------

    def _compute_buildable_area(self):
        """Return the buildable polygon after applying setbacks.

        If the input is the site boundary, setbacks are applied as a
        negative buffer.  If the user chose 'input is already buildable'
        (setbacks both 0), the geometry is returned unchanged.
        """
        setback = self.params.get("setback_boundary", 0.0) + self.params.get(
            "setback_road", 0.0
        )

        site = make_valid(self.site)

        if setback <= 0:
            return site

        buildable = site.buffer(-setback)

        if buildable.is_empty:
            raise ValueError(
                f"The combined setback ({setback:.1f} m) exceeds the site geometry. "
                "Reduce the setback distances or choose a larger site."
            )

        return make_valid(buildable)

    # ------------------------------------------------------------------
    # Step 2 – row pitch
    # ------------------------------------------------------------------

    def _compute_row_pitch(self) -> float:
        """Return the centre-to-centre row pitch in metres."""
        if self.params["pitch_mode"] == "direct":
            return float(self.params["row_pitch"])

        # GCR mode: pitch = projected_panel_depth / GCR
        panel_h = self.params["panel_height"]
        tilt = math.radians(self.params["tilt_deg"])
        projected_depth = panel_h * math.cos(tilt)
        gcr = self.params["gcr"]
        if gcr <= 0:
            raise ValueError("GCR must be greater than 0.")
        return projected_depth / gcr

    # ------------------------------------------------------------------
    # Step 3 – row line generation (azimuth-aligned frame trick)
    # ------------------------------------------------------------------

    def _generate_row_lines(self, buildable, row_pitch: float) -> list:
        """Generate row centre-lines clipped to the buildable area.

        Works in an azimuth-aligned local frame:
        1. Rotate buildable by -azimuth so rows become horizontal.
        2. Sweep horizontal lines at row_pitch intervals across the bbox.
        3. Rotate lines back and clip to original buildable area.
        """
        azimuth_deg = self.params["azimuth_deg"]

        # Work with the union if MultiPolygon
        if buildable.geom_type == "MultiPolygon":
            work_geom = unary_union(buildable.geoms)
        else:
            work_geom = buildable

        centroid = work_geom.centroid
        cx, cy = centroid.x, centroid.y

        # Rotate to row-aligned frame
        rotated = rotate(work_geom, -azimuth_deg, origin=(cx, cy), use_radians=False)
        minx, miny, maxx, maxy = rotated.bounds
        margin = max(maxx - minx, maxy - miny) * 0.1 + row_pitch

        # Generate horizontal lines in rotated frame
        y_positions = np.arange(miny, maxy + row_pitch, row_pitch)

        row_lines = []
        for y in y_positions:
            line_rot = LineString([(minx - margin, y), (maxx + margin, y)])
            # Rotate back to real-world frame
            line_real = rotate(line_rot, azimuth_deg, origin=(cx, cy), use_radians=False)
            # Clip to buildable area
            clipped = line_real.intersection(buildable)
            if not clipped.is_empty:
                row_lines.append(clipped)

        return row_lines
