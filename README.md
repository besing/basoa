# Basoa 🌲

[Basoa](https://basoa.eu/) is a free hiking planner for Spain. Find routes near a town or your current location, compare them on a map, and see which have public transport nearby.

## What you can do

- Search by place or trail name and filter by distance, elevation gain, route shape, and nearby public transport.
- Explore routes on hiking, street, and aerial maps. Open an outing for its elevation profile, trailhead directions, and GPX download where available.
- Compare route shapes using detailed SVG previews in search results, and browse credited trail photos on route pages where available.
- Check nearby transit stops and operator links, along with weather forecasts for the trailhead and, where supported, the highest point on the route.

Basoa is a planning aid. Check official trail restrictions, weather warnings, and current timetables before setting out.

See the [Basoa 1.1 release notes](https://github.com/besing/basoa/releases/tag/1.1) for the catalogue size and photo coverage.

## Data and credits

| What | Source |
| --- | --- |
| Trail catalogue and tracks | [Senderos FEDME](https://www.arcgis.com/home/item.html?id=f2ab228e751a42089d91f50629e4f40b) (GR, PR and SL trails), Caminos Naturales, Vías Verdes, Camino de Santiago, Camino del Cid, Caminos a Guadalupe, and walking routes in Spain’s national parks. [Trail sources and credits](assets/data/trail-networks/README.md) |
| Elevation | Publisher track elevations where usable, with Copernicus GLO-30 used for reviewed tracks that needed a replacement profile. [Elevation sources and credits](assets/data/trail-networks/README.md#elevation-profiles) |
| Trail photos | Wikimedia Commons. Each gallery links to the original photo and lists its photographer and licence. |
| Maps and boundaries | [Maptoolkit](https://www.maptoolkit.org/) and [OpenFreeMap](https://openfreemap.org/), using [OpenStreetMap contributor data](https://www.openstreetmap.org/copyright). Spain's province boundaries and PNOA aerial imagery come from [IGN/CNIG](https://www.ign.es/). |
| Public transport | Published schedules from Spain's [National Access Point](https://nap.transportes.gob.es/), subject to its [data licence](https://nap.transportes.gob.es/licencia-datos) and the original providers' terms. |
| Place search and weather | [Geoapify](https://www.geoapify.com/) for place search and [Open-Meteo](https://open-meteo.com/) for forecasts. |

See the [bundled data credits](assets/data/SOURCES.txt) and the [site's legal notice](https://basoa.eu/legal/) for more detail. Third-party assets retain their own licences, including the [DM Sans](frontend/public/fonts/DM-Sans-LICENSE.txt) and [Sekuya](frontend/public/fonts/Sekuya-LICENSE.txt) fonts under SIL OFL 1.1 and the [weather icons](frontend/public/images/weather/LICENSE) under MIT.

## Stack and hosting

Astro and TypeScript render the frontend, with MapLibre GL JS for interactive maps. Django and Django REST Framework serve the API and GPX downloads. PostgreSQL with PostGIS stores the trail catalogue and handles spatial queries.

The live site runs in a Docker container on Render in Frankfurt, with Caddy routing requests to Astro and Django. Neon hosts the PostGIS database.

See the [privacy notice](https://basoa.eu/privacy/) for how the site handles location and other visitor data.

## Publishing trail previews

Generate and review a full thumbnail directory from the local release catalogue. Validate the package before uploading:

```sh
python scripts/publish_trail_thumbnails.py PATH_TO_THUMBNAILS
```

For publication, install `boto3` in your publishing environment and use the standard AWS credential chain. Set `BASOA_THUMBNAIL_S3_ENDPOINT` for an S3-compatible endpoint. The uploader can also use the existing `BASOA_PHOTO_S3_ENDPOINT`.

```sh
python scripts/publish_trail_thumbnails.py PATH_TO_THUMBNAILS --bucket BUCKET --apply
```

Set `BASOA_THUMBNAIL_BASE_URL` on the Astro service to the bucket's public HTTPS URL with the `/trail-thumbnails` prefix. Allow cross-origin GET requests from the site for the manifest. The uploader validates all referenced files, uploads the SVGs, then replaces `thumbnails.json`. Serve that manifest with revalidation so browsers pick up the replacement. Without the setting, the app looks for the same files at `frontend/public/trail-thumbnails`.

## Licence

Basoa's original source code is available under the [MIT License](LICENSE).
Third-party data and assets are governed by the terms listed in Data and credits.
