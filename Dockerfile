FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

ENV DJANGO_SETTINGS_MODULE=config.settings_production

RUN apt-get update \
    && apt-get install -y --no-install-recommends gdal-bin libgeos-dev \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --upgrade pip && pip install -r ./backend/requirements.txt

COPY . .

EXPOSE 8000

CMD ["sh", "-c", "python backend/manage.py migrate --noinput && python backend/manage.py collectstatic --noinput && exec gunicorn config.wsgi:application --chdir backend --bind 0.0.0.0:${PORT:-8000} --workers 1 --timeout 300 --access-logfile - --access-logformat '%(h)s %(t)s \"%(m)s\" %(s)s %(b)s \"%(a)s\"' --error-logfile -"]
