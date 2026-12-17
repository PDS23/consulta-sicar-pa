# WMS reference (no token)

SEMAS-PA publishes a public GeoServer. This project uses it as a **complement**
to the token-based API: it needs no login, but it covers less.

```
https://car.semas.pa.gov.br/site/geoserver/secar-pa/wms     (WMS 1.1.1, 77 layers)
```

No WFS is exposed (404). Everything below was found by experiment and may change
without notice.

## Rules that matter

| Rule | Why |
|---|---|
| Send a custom `User-Agent` | The default `python-requests` / `urllib` UA gets **403**. |
| Retry only on 429/5xx | A 403 or a `ServiceException` is deterministic, retrying does not help. |
| Validate the CAR code (`^[A-Z]{2}-\d{7}-[A-Z0-9]{32}$`) | It is interpolated into a `CQL_FILTER`; validation prevents filter injection. |

## 1. Locate the property and get its geometry

`GetMap` as KML, filtered by CAR code:

```
GetMap?service=WMS&version=1.1.1&request=GetMap
  &layers=secar-pa:vw_imovel_base_referencia
  &CQL_FILTER=cod_imovel='<CAR>'
  &bbox=-59,-10,-46,3&srs=EPSG:4674&width=256&height=256
  &format=application/vnd.google-earth.kml+xml
  &format_options=kmscore:100
```

`kmscore:100` forces vector output (otherwise the KML is a raster overlay). The
polygon coordinates give the property's bounding box.

## 2. Query each layer around the property

`GetFeatureInfo` with a **tight window**:

* `bbox` = property bbox ± 1e-5°, `width=height=101`, `x=y=50`
* `buffer=51`, `feature_count=1000`, `info_format=application/json`

Wide windows reach neighbouring rows whose geometry has an inconsistent SRID and
the server fails the **whole layer** with *"Operation on two geometries with
different SRIDs"*. The tight window avoids that. Neighbours can still cross the
window, so results are filtered client-side by `idt_imovel == id_imovel`.

Filtering by `codigo=` on `vw_imovel_geom_uni` does not work; use bbox + client
filter. `cod_imovel` works on `vw_imovel_base_referencia`.

## 3. Dates

The JSON output shifts timestamps by +3 h. `info_format=text/plain` returns the
naive UTC value, equal to the API's `dataProtocolo`. The "ficha" is therefore
read as `text/plain` and converted to Brasília time (`America/Sao_Paulo`).

## What the WMS provides

* **Ficha** (`vw_imovel_geom_uni`): status (`AT`/`PE`/`SU`/`CA`), type
  (`IRU`/`AST`/`PCT`), area, municipality (IBGE), protocol/update dates and the
  holder names and CPF/CNPJ (**personal data**, see the notice in the README).
* **Areas by theme**: consolidated area, administrative easement, proposed legal
  reserve, native vegetation, APP art. 61-A, APP of lakes and ponds.
* **Geometries** as GeoJSON (EPSG:4674), exported **without** personal data.

Multiple holders come as comma-separated lists. Company names can contain commas,
so when the name and document counts differ the pairing is not guessed.

## What it does not provide

* **Calculated layers**: total APP, legal-reserve balance and liability, the
  Regularidade table and the Demonstrativo are produced by the SEMAS engine and
  cannot be recomputed from the WMS geometry. Plain "vectorized" areas match;
  "calculated" ones do not.
* **Fresh status**: the WMS status lags the portal. In the validation, 3 of 4
  properties that the API reports as *Suspenso* appeared as *Ativo*. The app
  warns about this and compares with the API when a token is present.
* **Some themes are missing** for some properties (e.g. no proposed RL or
  vegetation layer). These are reported as `vazio`, never as zero.
* **Rivers** (`curso_dagua_*`) are excluded: the result varies with the window
  and does not close with the API.
* No restrictions, deforestation or embargo data (those are separate, restricted
  sources).

## Validation (4 real properties, aggregated)

| Check | Result |
|---|---|
| Theme areas vs. API | 18 of 19 identical to 14 digits; the 1 exception is a theme absent from the WMS |
| Holder name, document and protocol date vs. API | 4 of 4 match (compared by hash) |
| Status vs. API | WMS `Ativo` for all 4; API says `Suspenso` for 3 |
| Time per property | about 3–6 s |

The test suite uses only synthetic data. An optional live check runs when the
`SICAR_WMS_CAR` environment variable is set to a CAR code:

```bash
SICAR_WMS_CAR=<codigo-car> python -m pytest tests/test_wms_live.py -s
```
