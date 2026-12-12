# SPDX-FileCopyrightText: 2026 Andrey Kotlyar <guitar0.app@gmail.com>
#
# SPDX-License-Identifier: AGPL-3.0-or-later

# Stage 1: Builder
FROM python:3.15.2-slim AS builder

WORKDIR /app

# Upgrade pip to fix known vulnerabilities, then install PDM
RUN pip install --no-cache-dir "pip==26.1.2" && pip install --no-cache-dir pdm

# Copy dependency files
COPY pyproject.toml pdm.lock ./

# Export dependencies to requirements.txt (production only, no dev/test)
RUN pdm export --no-hashes -o requirements.txt --prod

# Stage 2: Production
FROM python:3.15.2-slim AS production

# Build arguments for versioning
ARG VERSION=unknown
ARG GIT_SHA=unknown
ARG BUILD_DATETIME=unknown

# Environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONFAULTHANDLER=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    VERSION=${VERSION} \
    GIT_SHA=${GIT_SHA} \
    BUILD_DATETIME=${BUILD_DATETIME}

WORKDIR /app

# Install system dependencies (libpango/cairo required by WeasyPrint).
#
# util-linux is pulled from trixie-security on top of whatever the base image
# ships. python:*-slim carries 2.41-5, which still has CVE-2026-53612..53615
# (mount(8) SUID privesc, libblkid overflow) and hard-fails the CRITICAL/HIGH
# Trivy gate in deploy.yml. Strict versioned deps make apt drag the rest of the
# source package along (mount, bsdutils, libblkid1, libmount1, libsmartcols1,
# libuuid1, liblastlog2-2, login), so naming util-linux alone is enough.
#
# apt is upgraded the same way: the base image ships 3.0.3, vulnerable to
# CVE-2026-109518 (RCE via hard link reuse on download retries); 3.0.4 from
# trixie-security drags libapt-pkg7.0 along.
#
# zlib1g likewise: the base image ships 1.3.1-1+b1, vulnerable to
# CVE-2026-76844 and CVE-2026-85091 (both HIGH); fixed in 1.3.1-1+deb13u1.
#
# libzstd1 too: 1.5.7+dfsg-1 has CVE-2026-124851 (HIGH, uninitialized buffer
# leaked through decompressed output); fixed in 1.5.7+dfsg-1+deb13u1.
#
# OpenSSL as well: 3.5.9-1~deb13u1 has CVE-2026-107494 and CVE-2026-124709
# (both HIGH, QUIC denial of service); fixed in 3.5.10-1~deb13u1. The binary
# packages libssl3t64, openssl and openssl-provider-legacy share one source,
# so all three are named.
#
# glibc also: 2.41-12+deb13u5 has CVE-2026-136270 (HIGH, privilege escalation
# via an unsanitized OUTPUT_CHARSET passed to setuid programs); fixed in
# 2.41-12+deb13u6. libc6 and libc-bin come from one source and must move
# together, so both are named.
#
# This is a stopgap, not a permanent hand-managed pin: the build uses
# `pull: true`, so once the python image is rebuilt against current
# trixie-security the line becomes a no-op and can be dropped.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    curl \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libpangocairo-1.0-0 \
    libcairo2 \
    libgdk-pixbuf-2.0-0 \
    libharfbuzz-subset0 \
    shared-mime-info \
    fonts-liberation \
    && apt-get install -y --no-install-recommends --only-upgrade util-linux apt zlib1g libzstd1 \
       libssl3t64 openssl openssl-provider-legacy libc6 libc-bin \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd --gid 1001 appuser \
    && useradd --uid 1001 --gid 1001 --shell /bin/bash --create-home appuser

# Copy requirements from builder
COPY --from=builder /app/requirements.txt .

# Upgrade pip to fix known vulnerabilities, then install dependencies
RUN pip install --no-cache-dir "pip==26.1.2" && pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY --chown=appuser:appuser manage.py ./
COPY --chown=appuser:appuser config/ ./config/
COPY --chown=appuser:appuser apps/ ./apps/

# Create directories for static files and logs
RUN mkdir -p /app/staticfiles /app/logs \
    && chown -R appuser:appuser /app/staticfiles /app/logs

# Switch to non-root user
USER appuser

# Expose port
EXPOSE 8000


CMD ["gunicorn", "--config", "config/gunicorn.py", "config.wsgi:application"]
