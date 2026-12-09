# Additional Spanish trail sources

The bundled catalogue includes 664 Caminos Naturales and 110 Vías Verdes walks. The review JSON pairs each source ID with walking or cycling evidence and, where available, a published surface. The data files also retain reviewed exclusions for the importer to report. Release or snapshot dates and attribution are in the review manifests.

| File stem | Source and preparation |
| --- | --- |
| `caminos-naturales` | [Licensed MAPA dataset distributed by Esri](https://www.arcgis.com/home/item.html?id=261af7bc14db4deab7a01a957e13709d). The bundled selection uses explicit *senderista* stage labels and official guides for Camí de Cavalls, Anaga–Chasna and Senda del Oso. The first selection focused on single-line day stages, with a provisional 35 km ceiling for stages selected solely from the *senderista* label. Seven hundred forty-one features were audited. Six rows share three ambiguous IDs and need a publisher crosswalk. |
| `vias-verdes-ign` | [IGN IGR-RT layer 9](https://certiserviciosgis.ign.es/servicios/rest/services/RT/igr_rt_viario/MapServer/9) contains 11,561 line segments grouped into 144 corridors by `Vial_id`. The selection uses active, continuous IGN geometry clipped to the start and end in the linked FFE route sheets. Endpoints had to fall within 40 m of the line and the clipped length within the larger of 150 m or 12% of the published distance. Where source descriptions and geometry disagree on the walk, hold the route for review. The [IGR-RT release licence](https://centrodedescargas.cnig.es/CentroDescargas/detalleArchivo?sec=11655655) supplies the credit. |
| `vias-verdes` | [Navarra IDENA](https://geoportal.navarra.es/es/idena/descargar) supplies Vía Verde del Irati from its WFS layer `IDENA:DOTACI_Lin_VVIrati`. Connected segments were joined in the Lumbier–Liédena direction. The [FFE track](https://rutas.viasverdes.com/es/m/via-verde-del-irati) identified which approach to use where the open IDENA data offered two branches. [Visit Navarra](https://www.visitnavarra.es/es/accesibilidad-visual-en-turismo-de-navarra) documents the compacted-earth and gravel surface. |
| `vias-verdes-ffe` | The [FFE itinerary index](https://viasverdes.com/itinerarios/) supplies the route IDs and route sheets for activity, surface, length and endpoints. The geometry is from the open IGN IGR-RT layer and is clipped to the FFE endpoints. The published selection includes 45 additional outings. |

## Import and audit

```sh
python manage.py bootstrap_catalogue
python manage.py import_trail_network CN caminos-snapshot.geojson \
  --review assets/data/trail-networks/caminos-naturales.review.json \
  --overlaps caminos-overlaps.csv --dry-run
python manage.py import_trail_network VV vias-verdes-corridors.geojson \
  --compare-caminos caminos-snapshot.geojson --overlaps vias-verdes-overlaps.csv --dry-run
```

GeoJSON must use longitude and latitude in WGS84. Caminos Naturales uses `id`, `camino`, `etapa` and `long_etapa` in kilometres. Normalize a Vías Verdes source to `id`, `name` and optional `length_km`. For IGN, group line features by `Vial_id` and keep a snapshot of the original segment mode, surface and service status fields for review.

The overlap report measures each track's length within 30 m of the other. It lists pairs when either track has at least 25% coverage. Near matches have at least 90% in both directions and single-line endpoints within 100 m, in either direction. A reviewed `equivalent_to` references the canonical published source ID. This retains the existing outing URL and lets Basoa show and search both names and network labels. Keep approximate matches separate unless the tracks have been reviewed as the same walk.

A full snapshot is useful for audit. Import only reviewed walking or shared records, with a source link and any required notes or orientation correction. An omitted or withheld route creates no outing on a fresh setup. A refresh updates known records without retiring previously published walks based on omissions in an upstream snapshot. Scope any withdrawal of an existing outing to a separate review.


## Elevation profiles

The importer prefers validated heights from the publisher’s GPX. For records whose publisher file has missing, invalid or placeholder heights, Copernicus GLO-30 is sampled bilinearly along the track at intervals of at most about 30 m. A distance-weighted filter suppresses short raster fluctuations across a 120 m window. The profile follows the modelled surface, so it can differ from walking height on bridges, in tunnels and under canopy. Existing source sections and gaps stay separate. To regenerate elevations, build a GDAL VRT from the appropriate public GLO-30 tiles and run `python3 scripts/sample_track_elevation.py INPUT DEM.vrt OUTPUT.geojson.gz`. The importer requires a usable sample at every point of each published track.

Elevation produced using [Copernicus WorldDEM-30](https://doi.org/10.5270/ESA-c5d3d65) © DLR e.V. 2010–2014 and © Airbus Defence and Space GmbH 2014–2018 provided under COPERNICUS by the European Union and ESA. All rights reserved. The Copernicus data providers accept no liability for this data.

The IGN bundle also includes Montes de Hierro from Traslaviña to Pobeña and Ojos Negros in both Aragón and the Comunitat Valenciana. Aragón is represented in two outings because the official programme identifies an unconditioned gap between Peracense and Santa Eulalia. The Valencia outing covers the published regional section and excludes the separate Xurra connection. Some smaller gaps in the IGN centreline remain as separate geometry sections.


## FFE coverage audit

The [reconciliation report](vias-verdes-ffe-coverage.csv) accounts for every one of the 135 entries across all seven pages of the official FFE index. The homepage separately advertises 143 programme itineraries, and the IGN snapshot has 144 corridor IDs. The audit uses the FFE index as its denominator and expires when that source changes.

Of the 135 FFE records, 9 were represented in the existing ten outings and 45 passed the new source checks. The remaining 81 have explicit dispositions. Twenty-two list a paved-only surface and were held under the initial hiking selection policy. Fifty-nine need walking-use, geometry or route-sheet review. A held record may still be suitable for hiking once it has enough evidence.

To reproduce the audit, run `python3 scripts/audit_vias_verdes.py INVENTORY.json` and compare the inventory with the original 11,561-record IGN segment snapshot using `python3 scripts/match_vias_verdes.py INVENTORY.json IGN_SEGMENTS.geojson assets/data/trail-networks/vias-verdes-ffe-crosswalk.json OUTPUT_DIR` with Shapely 2.2 and pyproj installed. The matcher uses segments marked in service, skips cycling-only IGN segments, checks that both official endpoints fall within 40 m of the same plausible corridor, and expects the resulting length to agree within 10% or 150 m, whichever is greater. It can follow multipart tracks in order across small source coordinate breaks up to 12 m while leaving a gap in the output linework. Unresolved tracks stay visible in the report. Sample candidate elevations and check overlaps before loading the new snapshot.

## Ministry stage and elevation audit

The [stage audit](caminos-naturales-stage-audit.csv) accounts for all 741 source features in the Esri snapshot. It uses the official [Caminos Naturales portal](https://caminosnaturales.es/es/red-de-caminos-naturales) to corroborate stages and recover GPX heights from both itinerary bundles and individual stage pages. The comparison checked route length, endpoints in both directions and proximity along both tracks. It rejects missing and implausible heights, and constant-height placeholders. KML marked as clamped to ground is used for geometry only. Existing route IDs and horizontal coordinates were kept when replacing profile heights. Three clearly labeled walking stages use the licensed ArcGIS geometry and Copernicus after the official file check.

The initial portal audit produced 493 walks. The subsequent national archive comparison replaced Copernicus with ministry heights where the source track matched the published geometry. The audit records 248 withheld features, including duplicate upstream IDs, cycling variants, stages covered by a publisher closure notice, and records whose equivalent geometry or suitability could not be established. The portal audit uses the 741-feature Esri snapshot. The separately acquired June 2026 national archive contains 733 features, all with varying Z values in the expected range. Its comparison is independent of the portal audit and matched 456 published Caminos Naturales outings.

For Vías Verdes, six existing tracks use official MAPA elevations where the ministry publishes the same walk. FFE's own public viewer offers GPX downloads with heights, but no redistribution terms were identified for those specific exports. CNIG explicitly licenses its separately distributed FFE product under CC BY 4.0. Preserve that distinction when choosing a publication source.

## Source terms and credits

| Source | Published reuse terms and Basoa attribution |
| --- | --- |
| [MAPA national Caminos Naturales archive](https://www.mapa.gob.es/es/cartografia-y-sig/ide/descargas/desarrollo-rural/red-caminos-naturales) | Free use with the ministry named as author and owner. Preserve the release and credit © Ministerio de Agricultura, Pesca y Alimentación. The June 2026 release was downloaded manually and the archive DBF records 27 July 2026. |
| [MAPA official route GPX](https://caminosnaturales.es/es/red-de-caminos-naturales) | The route portal links to the [ministry reuse notice](https://www.mapa.gob.es/es/atencion-al-ciudadano/aviso-legal). It permits reuse with source attribution, subject to third-party rights, and requires preservation of published date and terms metadata. Manifest fields identify the source page and archive; Basoa credits the ministry. |
| [MAPA ArcGIS edition](https://www.arcgis.com/home/item.html?id=261af7bc14db4deab7a01a957e13709d) | The item identifies MAPA as producer and applies CC BY 4.0 to this distribution. Basoa credits MAPA and marks the geometry as derived. |
| [IGN transport network](https://centrodedescargas.cnig.es/CentroDescargas/detalleArchivo?sec=9150724) | CC BY 4.0-compatible publication terms. Use the specified 2026 IGR-RT derived-product credit with the SCN source. |
| [IDENA / Gobierno de Navarra](https://geoportal.navarra.es/es/idena/descargar) | The public SITNA vector data uses CC BY 4.0. Credit IDENA / Gobierno de Navarra and identify the geometry as derived. |
| [FEDME](https://centrodedescargas.cnig.es/CentroDescargas/detalleArchivo?sec=11017951) | CC BY 4.0. Basoa uses the release-specific derived FEDME credit. |
| [Copernicus GLO-30 Public](https://doi.org/10.5270/ESA-c5d3d65) | The GLO-30 licence permits adaptations and requires the derived-data credit and liability notice. Basoa includes both wherever it exports those heights or identifies the source on the detail page. |
| [FFE Vías Verdes via CNIG](https://centrodedescargas.cnig.es/CentroDescargas/vias-verdes) | The CNIG distribution is licensed under CC BY 4.0 FFE Vías Verdes and specifies a derived-product credit. Basoa uses CNIG geometry and elevation for new greenways and retains IGN and IDENA geometry for earlier outings. FFE viewer GPX downloads are used for comparison only because their separate reuse terms are unverified. |

Before the CNIG import, after national-archive reconciliation, 458 of 493 Caminos Naturales and six of 55 Vías Verdes use ministry elevations. The remaining 35 Caminos Naturales and 49 Vías Verdes use Copernicus. The fallback covers missing or unusable upstream elevations, and cases where an available official elevation file follows a different track. The national archive's heights were only transferred to a track with a matching alignment, preserving existing route IDs and linework.


## CNIG Vías Verdes import

The [CNIG crosswalk](vias-verdes-cnig-crosswalk.csv) links all 135 FFE itinerary entries to the August 2026 CNIG GPX distribution. Ribera Costera resolves to Manuel based on both trailheads and the 1.77 km itinerary length. The other CNIG Ribera Costera file is the separate Xàtiva–Carcaixent section.

The [import audit](vias-verdes-cnig-import-audit.csv) records 55 new outings and 47 elevation updates. The CNIG import includes paved greenways and permits explicitly reviewed entries with incomplete walking-use or surface metadata. It still requires a conditioned CNIG track with usable elevation and a length and alignment that agree with the itinerary. For duplicated GPX linework, the preparer traces licensed CNIG edges against the FFE viewer alignment, which is used only as a reference. It checks endpoint proximity and length, requires at least 98% of the reference alignment to be within 35 m of the recovered route, and preserves small gaps between source segments. The FFE national brochure corroborates the CNIG lengths for Toledo and Castro–Traslaviña, whose route sheets repeat the same endpoint. Alfara’s sheet lists both endpoints as latitude/longitude degree strings. Twenty-six itinerary geometry discrepancies remain open, including cases where the official download covers only part of the itinerary. For existing routes it keeps the original horizontal coordinates and transfers interpolated CNIG heights only when every stored point lies within 25 m of a sample on the official track. Seven outings retain Copernicus profiles and one retains a ministry profile.

Regenerate the snapshot and audit with `python3 scripts/prepare_cnig_vias_verdes.py DATA_DIR FFE_INVENTORY.json CNIG_BATCH_DIR IMPORT_AUDIT.csv --ffe-reference FFE_VIEWER_GPX_DIR` with Shapely and pyproj installed. The CNIG snapshot loads after the earlier greenway snapshots during catalogue bootstrap.

## National walking stages

The [recovery audit](caminos-naturales-recovery-audit.csv) accounts for each of the 209 previously unmatched Esri rows. The comparison uses the ministry's 3D archive, the portal GPX files and the IGN Caminos Naturales service. It requires at least 97% coverage in both directions within 30 m and a comparable track length. The 171 recovered stages have official elevation at every point. Walking use is documented for 56 and retained as unverified for the other 115 by explicit catalogue approval. The remaining 38 have mismatched geometry, unresolved multipart joins, sparse points or suspect elevation.

The [Santiago](camino-santiago-audit.csv), [Camino del Cid](camino-cid-audit.csv) and [Guadalupe](caminos-guadalupe-audit.csv) audits account for the original IGN service records by stable route and stage ID. Santiago uses the Spanish route group. The Camino del Cid source is IGN's dedicated walking layer. Each stage is its own outing. Source credits are recorded in the manifests and on the outing. The import retains official profiles when usable and samples Copernicus only for coherent geometry with an unusable official profile. It holds tracks with unexplained long point spacing or multipart breaks. Regenerate the bundles with `python3 scripts/prepare_ign_walking_networks.py IGN_EXPORT_DIR DATA_DIR CS CD CG --raster DEM.vrt`.

## National park routes

The [national park audit](national-parks-audit.csv) covers 456 GPX files matched to 385 KML route IDs across all 16 park archives. ZIP integrity and the corresponding individual downloads were verified. The import added 345 independent walking routes, including 330 with publisher heights and 15 with Copernicus fallback. Supplementary variants and branches were audited as components of their parent routes. Exact horizontal geometry was compared against the local catalogue and within the park batch. The duplicate Ojén–Istán route is represented by PN:16-427. CNIG specifies the derived-product credit for this release as recorded in the review manifest.
