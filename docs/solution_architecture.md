# Terra-Range Solution Architecture

## Brief summary

Terra-Range is an Earth-observation and climate-intelligence platform for
rangeland resilience in Marsabit County, Kenya. It combines satellite and
climate observations, population and livelihood context, water information,
and seasonal or field observations to produce ward-level and 5 km-grid
indicators.

The system separates raw observations, derived indicators, interpreted alerts,
and restricted conflict context. Python data pipelines prepare reproducible
runs, Django serves the web and APIs, PostGIS stores structured data, TiTiler
and pg_tileserv provide geospatial services, and a consent-gated messaging
layer delivers SMS or WhatsApp information. Human reviewers validate signals
and coordinate actions; Terra-Range does not present an unvalidated score as
a probability or make operational decisions autonomously.

## Solution architecture

```mermaid
flowchart TB
    subgraph Sources["External and field data sources"]
        EO["MODIS NDVI<br/>CHIRPS rainfall<br/>JRC surface water"]
        SOC["Population<br/>livelihood zones<br/>food-security bulletins"]
        OPS["Water points<br/>market and ranger data"]
        LC["Alternative ESA CCI/C3S MRLC<br/>annual land-cover classes<br/>about 300 m"]
        GEE_LC["Google Earth Engine<br/>GOOGLE/DYNAMICWORLD/V1<br/>Sentinel-2 label; 10 m"]
        FIELD["Kobo / field observations"]
        RESTRICTED["Authorised conflict events"]
    end

    subgraph Config["Versioned configuration"]
        YAML["sources.yaml<br/>indicators.yaml<br/>species.yaml<br/>pilot.yaml"]
    end

    subgraph Pipeline["Python geospatial pipeline"]
        ACQ["Acquisition"]
        VAL["Validation and QA"]
        GRID["5 km analysis grid<br/>EPSG:32637"]
        IND["Indicators and rollups"]
        PACKAGE["GeoParquet / COG<br/>+ manifest.json"]
        RPIPE["Restricted entrypoint"]

        ACQ --> VAL --> GRID --> IND --> PACKAGE
    end

    subgraph Storage["PostgreSQL / PostGIS"]
        GEO["Geography, boundaries<br/>and ward indicators"]
        OBS["Observations and<br/>assessment runs"]
        FIELDDB["Fieldwork and water points"]
        PIXEL["Raster values and<br/>seasonal outlook metadata"]
        LCSHARE["LandCoverShare<br/>product × year × ward × class"]
        RUNS["IngestRun<br/>ingestion status and counts"]
        MSG["Recipients, locations,<br/>consent and delivery logs"]
        SEC["Restricted tables"]
    end

    subgraph LCImport["Historical land-cover ingestion"]
        LCRAW["Local source GeoTIFFs<br/>backend/data/raw/landcover/esa_cci_300m/"]
        CCIJOB["update_landcover<br/>file-based CCI command"]
        CCIHIST["Windowed per-ward class histogram<br/>exclude nodata and pixels outside ward"]
        GEEJOB["update_landcover_gee<br/>annual per-pixel label mode<br/>10 m ward histograms"]
        LCRAW --> CCIJOB --> CCIHIST
    end

    subgraph Services["Application and geospatial services"]
        DJ["Django API and admin"]
        LCAP["GET /api/v1/boundaries/land-cover/<br/>year-selectable ward shares"]
        TILES["TiTiler<br/>raster COGs"]
        VT["pg_tileserv<br/>PostGIS vector tiles"]
        WEB["MapLibre / Chart.js<br/>dashboard"]
    end

    subgraph Delivery["Messaging and last-mile delivery"]
        AT["Africa's Talking"]
        WA["Meta WhatsApp"]
        CONSENT["Consent state machine"]
        WEBHOOK["Inbound and delivery webhooks"]
    end

    subgraph Review["Human-led decision process"]
        HUMAN["Review and verify"]
        ACTION["Prepare, coordinate<br/>and communicate action"]
    end

    EO --> ACQ
    SOC --> ACQ
    OPS --> ACQ
    LC --> LCRAW
    GEO --> CCIHIST
    CCIHIST --> LCSHARE
    CCIJOB --> RUNS
    GEE_LC --> GEEJOB
    GEO --> GEEJOB
    GEEJOB --> LCSHARE
    GEEJOB --> RUNS
    FIELD --> FIELDDB
    RESTRICTED --> RPIPE

    YAML --> ACQ
    YAML --> IND
    YAML --> CONSENT

    PACKAGE --> GEO
    PACKAGE --> OBS
    PACKAGE --> PIXEL
    FIELDDB --> DJ
    GEO --> DJ
    OBS --> DJ
    PIXEL --> DJ
    LCSHARE --> LCAP
    LCAP --> WEB
    RPIPE --> SEC

    GEO --> VT
    PIXEL --> TILES
    DJ --> WEB
    VT --> WEB
    TILES --> WEB

    DJ --> CONSENT
    CONSENT --> AT
    CONSENT --> WA
    AT --> WEBHOOK
    WA --> WEBHOOK
    WEBHOOK --> CONSENT

    WEB --> HUMAN
    AT --> HUMAN
    WA --> HUMAN
    SEC -. "separate authorised review" .-> HUMAN
    HUMAN --> ACTION
    ACTION -. "field feedback" .-> FIELDDB
```

## Component responsibilities

| Component | Responsibility |
|---|---|
| External data sources | Provide environmental, demographic, livelihood, water, market, field, and authorised restricted-context inputs. |
| Python pipeline | Acquire and validate inputs, calculate indicators on the 5 km grid, apply masks and produce reproducible outputs and manifests. |
| Historical land-cover import | `update_landcover_gee` creates annual Dynamic World modal-label maps and reduces them to ward class shares in Earth Engine. The optional `update_landcover` command reads ESA CCI/C3S GeoTIFFs in ward windows. Both store compact, product-specific ward/year/class shares, not rasters. |
| PostgreSQL / PostGIS | Persist boundaries, ward and pixel indicators, water points, observations, assessments, consent state, and delivery records. |
| Django | Serve dashboard pages and REST-style APIs, ingest pipeline runs, operate the admin, and enforce application and messaging rules. |
| TiTiler | Serve raster imagery from Cloud Optimized GeoTIFF data. |
| pg_tileserv | Serve vector tiles directly from PostGIS. |
| Web dashboard | Visualise boundaries, indicators, trends, water points, and seasonal outlook information. |
| Messaging service | Manage channel-specific opt-in, opt-out and language preferences, WhatsApp language selection (English, Kiswahili, Arabic, Amharic, Somali and Oromo), location conversations, inbound deduplication, provider adapters, and consent-gated delivery. |
| Human review | Validate unusual or consequential signals, assess context, and decide operational next steps. |
| Restricted pipeline | Keep authorised conflict or sensitive information in isolated tables and authorised workflows. |

On WhatsApp, `JOIN` opens the language selector before the consent prompt; replying with a number selects the WhatsApp language, while `LANGUAGE` opens the selector again. SMS language remains independent. Localized copy is an initial draft and needs review by fluent speakers before production.

## Primary data flows

### 1. Environmental and socio-economic data

1. The pipeline downloads or receives registered source data.
2. Source metadata, methodology versions, quality checks, and processing
   parameters are recorded.
3. Data is aligned to the Marsabit 5 km grid and relevant masks.
4. Raw observations and derived indicators remain distinct.
5. Outputs are exported with provenance and a manifest.
6. Django management commands ingest approved run outputs into PostGIS.
7. Ward rollups and data-quality information are exposed through Django APIs.
8. Raster products are served by TiTiler and vector products by pg_tileserv.

### 2.1 Historical land cover

The selected GEE path uses
[`GOOGLE/DYNAMICWORLD/V1`](https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1),
a 10 m Sentinel-2-derived near-real-time land-cover collection. It does not
download or retain global rasters.

1. Authenticate Earth Engine and set `EE_PROJECT` to a Google Cloud project
   enabled for Earth Engine.
2. `python backend/manage.py update_landcover_gee --start-year 2015
   --end-year 2026` filters Dynamic World observations to each year and the
   ward area. For every pixel, the most frequent valid `label` in that year's
   observations becomes its annual class; the current year's result is
   year-to-date.
3. Earth Engine reduces the annual label map to a class histogram per ward at
   10 m. Only these small histograms are returned to the backend. Class
   counts, valid-pixel totals, percentages, product/year, and methodology
   version are stored in `LandCoverShare`; each year's replacement is
   transactional. `IngestRun` records the run outcome.
4. `GET /api/v1/boundaries/land-cover/?product=dynamic-world-v1&year=YYYY`
   returns the Dynamic World class labels and ward-level shares. The dashboard
   colors each ward by the selected class's share; it is not a pixel-boundary
   map.

ESA CCI/C3S remains an optional file-based source: put georeferenced annual
GeoTIFFs with original CCI class codes in
`backend/data/raw/landcover/esa_cci_300m/` and run `update_landcover`.
Its 300 m classes are kept separate from Dynamic World through the product key
and product-specific class metadata.

Dynamic World begins on June 27, 2015, so 2015 is partial. A 2026 import
executed before year-end is also partial and should be treated as provisional.

**Current data status:** the deployed database has Dynamic World annual ward
summaries for 2015–2026. The 2015 series is partial, and 2026 is year-to-date.
For another environment, apply the `LandCoverShare` migration, configure Earth
Engine authentication and `EE_PROJECT`, then run the importer above.

### 2. Field verification
1. Kobo or field tools collect local observations.
2. Fieldwork records are linked to the relevant area and observation period.
3. Field evidence is available alongside satellite-derived indicators.
4. Verified findings feed human review and future model or threshold validation.

### 3. Alert and advisory delivery

1. A ward indicator or review process produces an advisory case.
2. The messaging engine selects recipients linked to the relevant ward.
3. SMS or WhatsApp consent is checked separately for the destination channel.
4. STOP is treated immediately and transactional events are deduplicated.
5. The provider adapter submits the message and records the outbound state.
6. Webhook callbacks update delivery state and inbound events.
7. Users can stop, request help, select locations, or request their ward status.

## Data and trust boundaries

- `Missing` values are stored as null or no-data values, never silently converted
  to zero.
- Observed, derived, reported, and restricted values use distinct status and
  storage conventions.
- Source data, processing code, configuration, methodology version, and run
  metadata provide traceability.
- Public and restricted pipelines, tables, and permissions are separated.
- Consent is recorded per recipient and channel with an append-only event
  history.
- Provider callbacks are deduplicated and protected with deployment-specific
  tokens or signature checks.
- Human review is required before consequential action; the system is designed
  to allocate attention, not to decide outcomes.

## Deployment view

The Docker Compose development stack includes:

- PostGIS / PostgreSQL
- the Django backend
- TiTiler
- pg_tileserv

The production Django deployment may use a managed PostgreSQL/PostGIS service
instead of the local PostGIS container. The standalone messaging profile uses
PostgreSQL and is deployed independently with a reverse proxy for HTTPS.
Africa's Talking and Meta webhooks must be reachable through public callback
URLs. The live environment should use HTTPS, explicit allowed hosts, a secure
Django secret, and managed database credentials rather than development
defaults.

## Architecture summary

Terra-Range has two tightly controlled execution zones: a data-science and
geospatial processing zone, and a public messaging zone. They share PostgreSQL
but maintain separate responsibilities and safeguards. A reproducible pipeline
turns registered sources into explainable indicators. Django exposes those
indicators and field records to analysts and users. Messaging components deliver
only consented, ward-relevant information. Sensitive context remains separate,
and people remain responsible for verification and action.
