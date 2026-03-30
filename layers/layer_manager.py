"""Creates and styles QGIS memory vector layers from layout results."""

from typing import List, Optional

from qgis.core import (
    QgsVectorLayer,
    QgsFeature,
    QgsGeometry,
    QgsField,
    QgsFields,
    QgsCoordinateReferenceSystem,
    QgsProject,
    QgsFillSymbol,
    QgsSingleSymbolRenderer,
    QgsSimpleFillSymbolLayer,
)
from PyQt5.QtCore import QVariant
from PyQt5.QtGui import QColor

from ..core.crs_utils import qgs_from_shapely


def _make_memory_layer(name: str, crs: QgsCoordinateReferenceSystem) -> QgsVectorLayer:
    """Create a blank in-memory polygon layer."""
    uri = f"Polygon?crs={crs.authid()}"
    layer = QgsVectorLayer(uri, name, "memory")
    return layer


def _apply_fill_style(
    layer: QgsVectorLayer,
    fill_color: QColor,
    stroke_color: QColor,
    stroke_width: float = 0.3,
    fill_opacity: int = 180,
) -> None:
    """Apply a simple fill symbol to the layer."""
    fill_color.setAlpha(fill_opacity)
    symbol = QgsFillSymbol.createSimple(
        {
            "color": fill_color.name(QColor.HexArgb),
            "outline_color": stroke_color.name(),
            "outline_width": str(stroke_width),
        }
    )
    layer.setRenderer(QgsSingleSymbolRenderer(symbol))
    layer.triggerRepaint()


class LayerManager:
    """Converts Shapely geometry results into styled QGIS vector layers."""

    def __init__(self, project: QgsProject, crs: QgsCoordinateReferenceSystem):
        self.project = project
        self.crs = crs

    # ------------------------------------------------------------------
    # Buildable area
    # ------------------------------------------------------------------

    def create_buildable_layer(self, buildable_geom, layer_name: str = "Buildable Area") -> QgsVectorLayer:
        """Create a polygon layer for the buildable area."""
        layer = _make_memory_layer(layer_name, self.crs)
        provider = layer.dataProvider()
        fields = QgsFields()
        fields.append(QgsField("area_ha", QVariant.Double))
        provider.addAttributes(fields)
        layer.updateFields()

        feat = QgsFeature()
        feat.setGeometry(qgs_from_shapely(buildable_geom))
        feat.setAttributes([round(buildable_geom.area / 10_000.0, 4)])
        provider.addFeatures([feat])
        layer.updateExtents()

        _apply_fill_style(
            layer,
            fill_color=QColor(80, 180, 80),
            stroke_color=QColor(40, 120, 40),
            stroke_width=0.5,
            fill_opacity=60,
        )
        return layer

    # ------------------------------------------------------------------
    # Panel tables
    # ------------------------------------------------------------------

    def create_tables_layer(
        self,
        table_geoms: list,
        row_assignments: List[int],
        layer_name: str = "Panel Tables",
    ) -> QgsVectorLayer:
        """Create a polygon layer with one feature per tracker table."""
        layer = _make_memory_layer(layer_name, self.crs)
        provider = layer.dataProvider()
        fields = QgsFields()
        fields.append(QgsField("row_id", QVariant.Int))
        fields.append(QgsField("table_id", QVariant.Int))
        fields.append(QgsField("area_m2", QVariant.Double))
        provider.addAttributes(fields)
        layer.updateFields()

        features = []
        for idx, (geom, row_id) in enumerate(zip(table_geoms, row_assignments)):
            feat = QgsFeature()
            feat.setGeometry(qgs_from_shapely(geom))
            feat.setAttributes([row_id, idx + 1, round(geom.area, 4)])
            features.append(feat)

        provider.addFeatures(features)
        layer.updateExtents()

        _apply_fill_style(
            layer,
            fill_color=QColor(30, 100, 200),
            stroke_color=QColor(10, 60, 140),
            stroke_width=0.2,
            fill_opacity=200,
        )
        return layer

    # ------------------------------------------------------------------
    # Individual panels
    # ------------------------------------------------------------------

    def create_panels_layer(
        self,
        panel_geoms: list,
        layer_name: str = "Individual Panels",
    ) -> QgsVectorLayer:
        """Create a polygon layer with one feature per panel."""
        layer = _make_memory_layer(layer_name, self.crs)
        provider = layer.dataProvider()
        fields = QgsFields()
        fields.append(QgsField("panel_id", QVariant.Int))
        provider.addAttributes(fields)
        layer.updateFields()

        features = []
        for idx, geom in enumerate(panel_geoms):
            feat = QgsFeature()
            feat.setGeometry(qgs_from_shapely(geom))
            feat.setAttributes([idx + 1])
            features.append(feat)

        provider.addFeatures(features)
        layer.updateExtents()

        _apply_fill_style(
            layer,
            fill_color=QColor(10, 50, 130),
            stroke_color=QColor(5, 30, 90),
            stroke_width=0.1,
            fill_opacity=220,
        )
        return layer

    # ------------------------------------------------------------------
    # Add to project
    # ------------------------------------------------------------------

    def add_layers_to_project(self, layers: List[QgsVectorLayer]) -> None:
        """Add a list of layers to the current QGIS project."""
        for layer in reversed(layers):  # reversed so buildable appears below tables
            self.project.addMapLayer(layer)
