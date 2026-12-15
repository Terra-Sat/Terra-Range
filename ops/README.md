# Operations

## Production web service

Build the web image from the repository root with the root `Dockerfile`. It uses
`config.settings_production`, applies database migrations and collects static
assets at container startup, then serves Django through Gunicorn. The image
includes GDAL and GEOS runtime libraries required by Django's PostGIS backend.
Do not use the development `runserver` command for a public deployment.

This is also the required settings profile for WhatsApp pasture summaries: it
installs `apps.geography` and reads the ward indicators from the PostGIS-backed
`DATABASE_URL`. Do not deploy the webhook with `config.settings_messaging`,
which intentionally omits geography for the standalone messaging service.

Configure these environment variables on the hosting service:

- `DATABASE_URL`: the managed PostgreSQL/PostGIS connection URL.
- `DJANGO_SECRET_KEY`: a unique, random Django secret; do not commit it.
- `ALLOWED_HOSTS`: comma-separated hostnames, without schemes. It currently
  defaults to `*` if unset, as a temporary deployment convenience. This disables
  Django's Host-header validation; replace it with the actual Render and custom
  domain hostnames before treating the service as production-ready.
- `CSRF_TRUSTED_ORIGINS`: optional comma-separated HTTPS origins. On Render, the
  `onrender.com` origin is inferred from `RENDER_EXTERNAL_HOSTNAME` if this is
  unset or empty. When setting this explicitly, include both the Render origin
  and any custom domain; the app does not trust arbitrary origins.
- `SECURE_HSTS_SECONDS`: leave unset (defaults to `0`) until HTTPS is confirmed;
  then consider enabling HSTS.

Run both database setup commands as the host's pre-deploy/release command:

```bash
python backend/manage.py migrate
python backend/manage.py load_locations --wards-geojson backend/data/wards.geojson
```

The location load is required for WhatsApp's county → sub-county → ward selection after a person
replies `YES`. It is safe to rerun after migrations; it updates locations by code.
The container's startup command applies Django migrations, runs `collectstatic`,
and then starts Gunicorn, binding to the host-provided `PORT` (or `8000` for
local container runs). Migrations create the land-cover summary and observation
tables used by the dashboard APIs.
Gunicorn starts with one worker to limit per-instance memory use; increase the
worker count only after checking Render memory and request concurrency.

For local production-settings checks, set all required variables and use
`DJANGO_SETTINGS_MODULE=config.settings_production`. Never put production
credentials in `.env.example` or commit a real `.env` file.
