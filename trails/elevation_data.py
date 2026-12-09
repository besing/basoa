"""Reject source elevation placeholders without treating individual zero values as missing."""

def placeholder_profile(segments):
    return bool(segments) and all(abs(height) < .01 for heights in segments for height in heights)


def track_elevation_summary(trail):
    values = (trail.track_ascent_m, trail.track_descent_m, trail.track_elevation_min_m, trail.track_elevation_max_m)
    return (None, None, None, None) if values == (0, 0, 0, 0) else values


COPERNICUS_ELEVATION_SOURCE = "https://doi.org/10.5270/ESA-c5d3d65"
MAPA_ELEVATION_ARCHIVE = (
    "https://www.mapa.gob.es/es/cartografia-y-sig/ide/descargas/desarrollo-rural/red-caminos-naturales"
)


def elevation_attribution(source):
    if source == "https://centrodedescargas.cnig.es/CentroDescargas/rutas-parques-nacionales":
        return "Obra derivada de Rutas Parques Nacionales 2021-2024 CC-BY 4.0 ign.es"
    if source == "https://centrodedescargas.cnig.es/CentroDescargas/vias-verdes":
        return "Elevation derived from Vías Verdes, © Fundación de los Ferrocarriles Españoles (FFE), distributed by CNIG, CC BY 4.0"
    official_ign_credits = {
        "CaminoSantiago": "FEAACS",
        "CaminoDelCid": "Consorcio Camino del Cid",
        "CaminosGuadalupe": "Red de Cooperación Caminos a Guadalupe",
        "CaminosNaturales": "Ministerio de Agricultura, Pesca y Alimentación",
    }
    for layer, owner in official_ign_credits.items():
        if source == f"https://nco.ign.es/server/rest/services/nco/{layer}/MapServer/1":
            return f"Elevation derived from IGN/CNIG data by {owner}, CC BY 4.0"
    if source == COPERNICUS_ELEVATION_SOURCE:
        return (
            "Elevation produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 "
            "and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS "
            "by the European Union and ESA; all rights reserved. "
            "Neither the licensor nor the entities responsible for the Copernicus programme "
            "or data delivery may be held liable for the Copernicus WorldDEM-30 data."
        )
    if source == MAPA_ELEVATION_ARCHIVE:
        return "Elevation from the Caminos Naturales national stage archive (June 2026) · © Ministerio de Agricultura, Pesca y Alimentación"
    if source and source.startswith("https://caminosnaturales.es/"):
        return "Elevation from the official Caminos Naturales track · © Ministerio de Agricultura, Pesca y Alimentación"
    return ""
