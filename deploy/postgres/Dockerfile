# Install PostGIS on the official multi-architecture PostgreSQL image so Apple
# Silicon can run the local database natively, without amd64 emulation.
FROM postgres:18-trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
    postgresql-18-postgis-3 postgresql-18-postgis-3-scripts \
    && rm -rf /var/lib/apt/lists/*
COPY init.sql /docker-entrypoint-initdb.d/10-postgis.sql
