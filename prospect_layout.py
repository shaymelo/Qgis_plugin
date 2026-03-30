"""Main QGIS plugin class for the Prospect Layout plugin."""

import os

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QAction

from qgis.core import QgsApplication
from qgis.gui import QgisInterface


class ProspectLayoutPlugin:
    """QGIS Plugin entry point."""

    def __init__(self, iface: QgisInterface):
        self.iface = iface
        self.dock = None
        self.action = None

    def initGui(self) -> None:
        """Create toolbar button and menu entry; initialise the dock widget."""
        icon_path = os.path.join(os.path.dirname(__file__), "icons", "icon.png")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QgsApplication.getThemeIcon("mActionAddLayer.svg")

        self.action = QAction(icon, "Prospect Layout", self.iface.mainWindow())
        self.action.setCheckable(True)
        self.action.setToolTip("Open the Prospect Layout tool")
        self.action.triggered.connect(self.toggle_dock)

        # Add to Plugins menu and toolbar
        self.iface.addPluginToMenu("&Prospect Layout", self.action)
        self.iface.addToolBarIcon(self.action)

        # Create dock (hidden by default)
        self._create_dock()

    def unload(self) -> None:
        """Remove the plugin toolbar button and close the dock."""
        self.iface.removePluginMenu("&Prospect Layout", self.action)
        self.iface.removeToolBarIcon(self.action)
        if self.dock is not None:
            self.iface.removeDockWidget(self.dock)
            self.dock.deleteLater()
            self.dock = None

    def toggle_dock(self) -> None:
        """Show or hide the dock widget."""
        if self.dock is None:
            self._create_dock()
        if self.dock.isVisible():
            self.dock.hide()
            self.action.setChecked(False)
        else:
            self.dock.show()
            self.action.setChecked(True)

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _create_dock(self) -> None:
        """Instantiate and register the dock widget."""
        from .ui.dock_widget import ProspectLayoutDock

        self.dock = ProspectLayoutDock(self.iface, self.iface.mainWindow())
        self.iface.addDockWidget(0x2, self.dock)  # Qt.RightDockWidgetArea = 0x2
        self.dock.visibilityChanged.connect(self._on_dock_visibility_changed)

    def _on_dock_visibility_changed(self, visible: bool) -> None:
        """Keep the toolbar button check state in sync with dock visibility."""
        if self.action is not None:
            self.action.setChecked(visible)
