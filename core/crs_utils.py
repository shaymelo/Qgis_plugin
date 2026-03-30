"""CRS detection and reprojection helpers for the Prospect Layout plugin."""

import math

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsGeometry,
    QgsVectorLayer,
    QgsPointXY,
)

try:
    from shapely.wkt import loads as shapely_loads
    from shapely.geometry.base import BaseGeometry
except ImportError:
    shapely_loads = None
    BaseGeometry = None


def get_projected_crs(layer: QgsVectorLayer) -> QgsCoordinateReferenceSystem:
    """Return a metric projected CRS suitable for distance calculations.

    If the layer CRS is already projected (map units = metres) it is returned
    as-is.  Otherwise an appropriate UTM zone CRS is selected from the centroid
    of the layer's bounding box.
    """
    crs = layer.crs()
    if not crs.isGeographic():
        # Already projected — assume metres
        return crs

    # Geographic CRS — pick UTM from layer centroid
    extent = layer.extent()
    centroid_lon = (extent.xMinimum() + extent.xMaximum()) / 2.0
    centroid_lat = (extent.yMinimum() + extent.yMaximum()) / 2.0

    # Transform centroid to WGS84 if needed
    if crs.authid() != "EPSG:4326":
        transform = QgsCoordinateTransform(
            crs,
            QgsCoordinateReferenceSystem("EPSG:4326"),
            QgsProject.instance(),
        )
        pt = transform.transform(QgsPointXY(centroid_lon, centroid_lat))
        centroid_lon, centroid_lat = pt.x(), pt.y()

    return utm_crs_from_lonlat(centroid_lon, centroid_lat)


def utm_crs_from_lonlat(lon: float, lat: float) -> QgsCoordinateReferenceSystem:
    """Return the UTM CRS EPSG for the given WGS84 lon/lat coordinates."""
    zone = int(math.floor((lon + 180) / 6)) + 1
    # Handle Norway/Svalbard special zones (simplified)
    if 56 <= lat < 64 and 3 <= lon < 12:
        zone = 32
    epsg = 32600 + zone if lat >= 0 else 32700 + zone
    crs = QgsCoordinateReferenceSystem(f"EPSG:{epsg}")
    if not crs.isValid():
        # Fallback to WGS84 / Pseudo-Mercator
        crs = QgsCoordinateReferenceSystem("EPSG:3857")
    return crs


def transform_geometry(
    geom: QgsGeometry,
    src_crs: QgsCoordinateReferenceSystem,
    dst_crs: QgsCoordinateReferenceSystem,
) -> QgsGeometry:
    """Reproject a QgsGeometry from src_crs to dst_crs."""
    if src_crs == dst_crs:
        return QgsGeometry(geom)
    transform = QgsCoordinateTransform(src_crs, dst_crs, QgsProject.instance())
    result = QgsGeometry(geom)
    result.transform(transform)
    return result


def shapely_from_qgs(qgs_geom: QgsGeometry):
    """Convert a QgsGeometry to a Shapely geometry via WKT."""
    if shapely_loads is None:
        raise ImportError("shapely is required. Install it with: pip install shapely")
    wkt = qgs_geom.asWkt()
    return shapely_loads(wkt)


def qgs_from_shapely(shapely_geom) -> QgsGeometry:
    """Convert a Shapely geometry to a QgsGeometry via WKT."""
    return QgsGeometry.fromWkt(shapely_geom.wkt)
