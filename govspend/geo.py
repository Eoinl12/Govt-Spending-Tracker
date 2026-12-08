"""Approximate county centroids (WGS84). The tracker publishes no project-level
coordinates, so the map plots county totals at these points. Values are rounded
hand-set centroids for display only, not survey data."""

COUNTY_CENTROIDS = {
    "Carlow": (52.72, -6.84), "Cavan": (53.99, -7.36), "Clare": (52.90, -8.98),
    "Cork": (51.95, -8.70), "Donegal": (54.90, -8.00), "Dublin": (53.35, -6.30),
    "Galway": (53.35, -8.85), "Kerry": (52.15, -9.55), "Kildare": (53.16, -6.80),
    "Kilkenny": (52.60, -7.25), "Laois": (52.99, -7.33), "Leitrim": (54.10, -8.00),
    "Limerick": (52.52, -8.62), "Longford": (53.73, -7.79), "Louth": (53.92, -6.50),
    "Mayo": (53.90, -9.30), "Meath": (53.65, -6.65), "Monaghan": (54.15, -6.95),
    "Offaly": (53.24, -7.60), "Roscommon": (53.75, -8.20), "Sligo": (54.15, -8.60),
    "Tipperary": (52.67, -7.82), "Waterford": (52.15, -7.65), "Westmeath": (53.53, -7.45),
    "Wexford": (52.45, -6.55), "Wicklow": (52.99, -6.37),
}
