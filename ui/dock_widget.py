"""DockWidget controller for the Prospect Layout plugin."""

import os
import traceback
from typing import List, Optional

from PyQt5 import uic
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDockWidget, QMessageBox, QApplication

from qgis.core import (
    QgsMapLayerProxyModel,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.gui import QgisInterface

from ..core.crs_utils import get_projected_crs, shapely_from_qgs, transform_geometry
from ..core.layout_engine import LayoutEngine
from ..layers.layer_manager import LayerManager

# Load UI from file
UI_PATH = os.path.join(os.path.dirname(__file__), "prospect_layout_dock.ui")
FORM_CLASS, _ = uic.loadUiType(UI_PATH)


class ProspectLayoutDock(QDockWidget, FORM_CLASS):
    """Main dock widget for the Prospect Layout plugin."""

    def __init__(self, iface: QgisInterface, parent=None):
        super().__init__(parent)
        self.iface = iface
        self.setupUi(self)
        self._setup_widgets()
        self._connect_signals()

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    def _setup_widgets(self) -> None:
        """Configure widget properties not expressible in .ui."""
        # Restrict layer combo to polygon layers
        self.cmbLayer.setFilters(QgsMapLayerProxyModel.PolygonLayer)

        # Style the Run button
        self.btnRun.setStyleSheet(
            "QPushButton { background-color: #1a6e2e; color: white; font-weight: bold; border-radius: 4px; }"
            "QPushButton:hover { background-color: #23903c; }"
            "QPushButton:pressed { background-color: #124d20; }"
            "QPushButton:disabled { background-color: #888; }"
        )

    def _connect_signals(self) -> None:
        """Wire UI signals to slot methods."""
        self.rdoGCR.toggled.connect(self._on_pitch_mode_changed)
        self.chkSkipSetback.toggled.connect(self._on_skip_setback_changed)
        self.btnRun.clicked.connect(self._on_run_clicked)

    # ------------------------------------------------------------------
    # Signal handlers
    # ------------------------------------------------------------------

    def _on_pitch_mode_changed(self, gcr_checked: bool) -> None:
        """Enable/disable GCR vs direct-pitch spinboxes."""
        self.spnGCR.setEnabled(gcr_checked)
        self.spnRowPitch.setEnabled(not gcr_checked)

    def _on_skip_setback_changed(self, skip: bool) -> None:
        """Disable setback controls when user declares input is already buildable."""
        self.grpSetbacks.setEnabled(not skip)

    # ------------------------------------------------------------------
    # Main action
    # ------------------------------------------------------------------

    def _on_run_clicked(self) -> None:
        """Collect parameters, run the layout engine, add result layers."""
        params = self._collect_params()
        errors = self._validate_params(params)
        if errors:
            QMessageBox.warning(
                self,
                "Prospect Layout — Validation Error",
                "\n".join(errors),
            )
            return

        self.btnRun.setEnabled(False)
        self.btnRun.setText("Running…")
        QApplication.processEvents()

        try:
            self._run_layout(params)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Prospect Layout — Error",
                f"Layout failed:\n\n{exc}\n\n{traceback.format_exc()}",
            )
        finally:
            self.btnRun.setEnabled(True)
            self.btnRun.setText("RUN LAYOUT")

    def _run_layout(self, params: dict) -> None:
        """Core execution: reproject, run engine, create layers, show stats."""
        layer: QgsVectorLayer = params["layer"]

        # Collect features
        if params["use_selected"] and layer.selectedFeatureCount() > 0:
            features = list(layer.selectedFeatures())
        else:
            features = list(layer.getFeatures())

        if not features:
            raise ValueError("No features found in the selected layer.")

        # Determine projected CRS for metric calculations
        proj_crs = get_projected_crs(layer)

        # Merge all features into a single Shapely geometry
        from shapely.ops import unary_union
        shapely_geoms = []
        for feat in features:
            qgs_geom = feat.geometry()
            # Reproject to metric CRS if needed
            reprojected = transform_geometry(qgs_geom, layer.crs(), proj_crs)
            shapely_geoms.append(shapely_from_qgs(reprojected))

        site_union = unary_union(shapely_geoms)

        # Run the layout engine
        engine = LayoutEngine(params, site_union)
        result = engine.run()

        # Create QGIS layers
        lm = LayerManager(QgsProject.instance(), proj_crs)
        layers_to_add = []

        if params.get("output_buildable", True):
            buildable_layer = lm.create_buildable_layer(result["buildable"])
            layers_to_add.append(buildable_layer)

        if params.get("output_tables", True) and result["table_geometries"]:
            # Build row assignments list (row index per table)
            row_assignments = _build_row_assignments(
                result["row_lines"], result["table_geometries"]
            )
            tables_layer = lm.create_tables_layer(
                result["table_geometries"], row_assignments
            )
            layers_to_add.append(tables_layer)

        if params.get("output_panels", False) and result["panel_geometries"]:
            panels_layer = lm.create_panels_layer(result["panel_geometries"])
            layers_to_add.append(panels_layer)

        lm.add_layers_to_project(layers_to_add)

        # Zoom to result
        if layers_to_add:
            self.iface.setActiveLayer(layers_to_add[0])
            self.iface.zoomToActiveLayer()

        self._display_results(result["stats"])

    # ------------------------------------------------------------------
    # Parameter collection & validation
    # ------------------------------------------------------------------

    def _collect_params(self) -> dict:
        """Read all widget values into a flat dictionary."""
        skip_setback = self.chkSkipSetback.isChecked()
        return {
            "layer": self.cmbLayer.currentLayer(),
            "use_selected": self.chkSelected.isChecked(),
            # Setbacks (set to 0 when skip is checked)
            "setback_boundary": 0.0 if skip_setback else self.spnSetbackBoundary.value(),
            "setback_road": 0.0 if skip_setback else self.spnSetbackRoad.value(),
            # Panel
            "panel_width": self.spnPanelWidth.value(),
            "panel_height": self.spnPanelHeight.value(),
            "orientation": "portrait" if self.rdoPortrait.isChecked() else "landscape",
            "tilt_deg": self.spnTilt.value(),
            "panel_power_wp": self.spnPanelPower.value(),
            # Layout
            "azimuth_deg": self.spnAzimuth.value(),
            "pitch_mode": "gcr" if self.rdoGCR.isChecked() else "direct",
            "gcr": self.spnGCR.value(),
            "row_pitch": self.spnRowPitch.value(),
            "modules_per_string": self.spnModulesPerString.value(),
            "strings_per_table": self.spnStringsPerTable.value(),
            "table_gap": self.spnTableGap.value(),
            "inrow_gap": self.spnInrowGap.value(),
            # Electrical
            "dc_ac_ratio": self.spnDCAC.value(),
            # Output flags
            "output_buildable": self.chkOutputBuildable.isChecked(),
            "output_tables": self.chkOutputTables.isChecked(),
            "output_panels": self.chkOutputPanels.isChecked(),
        }

    def _validate_params(self, params: dict) -> List[str]:
        """Return a list of validation error strings (empty = valid)."""
        errors = []
        if params["layer"] is None:
            errors.append("Please select a polygon layer.")
        if params["panel_width"] <= 0 or params["panel_height"] <= 0:
            errors.append("Panel dimensions must be greater than 0.")
        if params["pitch_mode"] == "gcr" and not (0 < params["gcr"] <= 1.0):
            errors.append("GCR must be between 0 (exclusive) and 1.0 (inclusive).")
        if params["pitch_mode"] == "direct" and params["row_pitch"] <= 0:
            errors.append("Row pitch must be greater than 0.")
        if params["dc_ac_ratio"] <= 0:
            errors.append("DC/AC ratio must be greater than 0.")
        if not params["output_buildable"] and not params["output_tables"] and not params["output_panels"]:
            errors.append("Select at least one output option.")
        return errors

    # ------------------------------------------------------------------
    # Results display
    # ------------------------------------------------------------------

    def _display_results(self, stats: dict) -> None:
        """Update the Results group box with computed statistics."""
        self.lblBuildableArea.setText(f"{stats['buildable_area_ha']:.2f} ha")
        self.lblTotalPanels.setText(f"{stats['total_panels']:,}")
        self.lblDCCapacity.setText(f"{stats['dc_capacity_mwp']:.3f} MWp")
        self.lblACCapacity.setText(f"{stats['ac_capacity_mw']:.3f} MW")
        self.lblEffectiveGCR.setText(f"{stats['effective_gcr']:.3f}")
        self.lblTotalTables.setText(f"{stats['total_tables']:,}")
        self.lblTotalRows.setText(f"{stats['total_rows']:,}")


# ------------------------------------------------------------------
# Helper: assign row indices to tables
# ------------------------------------------------------------------

def _build_row_assignments(row_lines: list, table_geoms: list) -> List[int]:
    """Return a list of row-index integers, one per table.

    Associates each table with the nearest row centre-line by checking
    which row line's buffer contains the table centroid.
    """
    from shapely.geometry import Point

    assignments = []
    for table in table_geoms:
        centroid = table.centroid
        best_row = 0
        best_dist = float("inf")
        for row_idx, row_line in enumerate(row_lines):
            if row_line is None or row_line.is_empty:
                continue
            dist = row_line.distance(centroid)
            if dist < best_dist:
                best_dist = dist
                best_row = row_idx + 1  # 1-based
        assignments.append(best_row)
    return assignments
