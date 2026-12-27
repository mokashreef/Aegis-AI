# Stage 1: Build Desktop HUD UI
FROM node:22-alpine AS frontend-builder
WORKDIR /app/apps/desktop-ui
COPY apps/desktop-ui/package*.json ./
RUN npm ci
COPY apps/desktop-ui ./
RUN npm run build

# Stage 2: Python Engine Runtime
FROM python:3.11-slim AS runtime
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/backend \
    HOME=/home/aegis \
    AEGIS_STORAGE_DIR=/app/storage

# Install runtime utilities. libportaudio2 is required at import time by
# sounddevice, which ships in backend/requirements.txt (voice stack in core
# since v2.0.0); without it the microphone/wake-word import fails in the
# container even though pip installed the wheel successfully.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ca-certificates \
    libportaudio2 \
    && rm -rf /var/lib/apt/lists/*

# Install Python requirements
COPY backend/requirements.txt ./backend/
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r backend/requirements.txt

# Copy source code and built frontend
COPY backend ./backend
COPY aegis.py pyproject.toml ./
COPY --from=frontend-builder /app/apps/desktop-ui/dist ./apps/desktop-ui/dist

# Run as a non-root user. All runtime state (SQLite db, logs, notes,
# plugin dir, model downloads, caches) lives under AEGIS_STORAGE_DIR
# (see backend/aegis_core/config.py), so that is the only path that
# must be writable; the application code stays read-only.
RUN groupadd --system aegis && \
    useradd --system --gid aegis --home-dir /home/aegis --create-home aegis && \
    mkdir -p /app/storage && \
    chown -R aegis:aegis /app/storage /home/aegis
USER aegis

# Expose Aegis HTTP & WebSocket port
EXPOSE 8420

# Health check. Probe IPv4 explicitly: uvicorn binds 0.0.0.0, while
# localhost may resolve to ::1 first and make the healthcheck flap.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -f http://127.0.0.1:8420/api/health || exit 1

# Start the core engine daemon
CMD ["python", "-m", "uvicorn", "aegis_core.main:app", "--host", "0.0.0.0", "--port", "8420"]


# Persist runtime state (AEGIS_STORAGE_DIR) across container recreation.
# Declared after the chown above so a fresh volume inherits aegis ownership.
VOLUME ["/app/storage"]
