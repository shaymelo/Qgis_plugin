"""DC/AC capacity and GCR statistics calculations."""


def compute_statistics(
    buildable_area_m2: float,
    table_count: int,
    modules_per_string: int,
    strings_per_table: int,
    panel_power_wp: float,
    panel_width_m: float,
    panel_height_m: float,
    dc_ac_ratio: float,
    row_count: int,
) -> dict:
    """Return a dictionary of layout statistics.

    Parameters
    ----------
    buildable_area_m2 : float
        Area of the buildable polygon in square metres.
    table_count : int
        Number of placed tables (trackers).
    modules_per_string : int
        Panels per string within a table.
    strings_per_table : int
        Strings per table.
    panel_power_wp : float
        Single panel DC power in watts-peak.
    panel_width_m : float
        Panel width in metres (short dimension).
    panel_height_m : float
        Panel height in metres (long dimension).
    dc_ac_ratio : float
        Ratio of DC peak power to AC power (typically 1.1 – 1.3).
    row_count : int
        Total number of distinct rows generated.

    Returns
    -------
    dict with keys:
        buildable_area_ha, total_panels, dc_capacity_mwp,
        ac_capacity_mw, effective_gcr, total_tables, total_rows
    """
    modules_per_table = modules_per_string * strings_per_table
    total_panels = table_count * modules_per_table
    dc_capacity_mwp = (total_panels * panel_power_wp) / 1_000_000.0
    ac_capacity_mw = dc_capacity_mwp / dc_ac_ratio if dc_ac_ratio > 0 else 0.0

    panel_footprint_m2 = panel_width_m * panel_height_m
    total_panel_area_m2 = total_panels * panel_footprint_m2
    effective_gcr = (
        total_panel_area_m2 / buildable_area_m2 if buildable_area_m2 > 0 else 0.0
    )

    return {
        "buildable_area_ha": buildable_area_m2 / 10_000.0,
        "total_panels": total_panels,
        "dc_capacity_mwp": dc_capacity_mwp,
        "ac_capacity_mw": ac_capacity_mw,
        "effective_gcr": effective_gcr,
        "total_tables": table_count,
        "total_rows": row_count,
    }
