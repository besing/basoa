FROM python:3.13-slim-trixie AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    gdal-bin libgeos-c1t64 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY manage.py .
COPY basoa ./basoa
# Retain startup compatibility until existing Render overrides are updated.
COPY weekend_hikes ./weekend_hikes
COPY trails ./trails
COPY assets/data ./assets/data
RUN DJANGO_DEBUG=1 python manage.py collectstatic --noinput \
    && useradd --create-home app && chown -R app:app /app
USER app
EXPOSE 8000
CMD ["sh", "-c", "exec gunicorn basoa.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 2 --threads 2 --timeout 60 --access-logfile - --error-logfile -"]
