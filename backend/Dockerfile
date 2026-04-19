FROM python:3.11-slim

WORKDIR /app

# Build arguments for offline support
ARG OFFLINE_BUILD=false
ARG PIP_CACHE_DIR=.pip-cache

# System dependencies
# libffi-dev / python3-dev: ansible-core; libkrb5-dev: gssapi (SSO)
# cairo/pango/gdk-pixbuf: WeasyPrint
RUN if [ "$OFFLINE_BUILD" = "true" ]; then \
        echo "Offline mode: Using apt-get update with local cache..." && \
        apt-get update && \
        apt-get install -y --no-install-recommends \
            gcc \
            python3-dev \
            libffi-dev \
            openssh-client \
            postgresql-client \
            libkrb5-dev \
            libcairo2 \
            libpango-1.0-0 \
            libpangoft2-1.0-0 \
            libgdk-pixbuf-2.0-0 \
            shared-mime-info \
            || echo "Warning: Some packages may not be available offline"; \
    else \
        echo "Online mode: Updating package lists and installing dependencies..." && \
        apt-get update && apt-get install -y \
            gcc \
            python3-dev \
            libffi-dev \
            openssh-client \
            postgresql-client \
            libkrb5-dev \
            libcairo2 \
            libpango-1.0-0 \
            libpangoft2-1.0-0 \
            libgdk-pixbuf-2.0-0 \
            shared-mime-info \
            && rm -rf /var/lib/apt/lists/*; \
    fi

# Copy pip cache directory to build context (if exists)
# Note: Build context is already backend/, so we copy from .pip-cache/ (not backend/.pip-cache/)
# The offline_install.sh script ensures backend/.pip-cache exists before building
COPY .pip-cache /tmp/pip-cache-build

# Python dependencies
COPY requirements.txt .

# Install Python packages
# If offline: Use local packages from build context
# If online: Install from PyPI
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    if [ "$OFFLINE_BUILD" = "true" ]; then \
        echo "Offline mode: Installing Python packages from local cache..." && \
        if [ -d "/tmp/pip-cache-build" ] && [ "$(find /tmp/pip-cache-build -type f ! -name '.gitkeep' 2>/dev/null | wc -l)" -gt 0 ]; then \
            pip install --no-cache-dir --no-index --find-links /tmp/pip-cache-build -r requirements.txt || \
            (echo "Warning: Some packages not found in cache, trying with index..." && \
             pip install --no-cache-dir -r requirements.txt); \
        else \
            echo "Warning: PIP cache directory not found or empty, falling back to online install..." && \
            pip install --no-cache-dir -r requirements.txt; \
        fi && \
        rm -rf /tmp/pip-cache-build; \
    else \
        echo "Online mode: Installing Python packages from PyPI..." && \
        pip install --no-cache-dir -r requirements.txt; \
    fi

# Application code
COPY . .

# Set PYTHONPATH to include /app
ENV PYTHONPATH=/app

# Copy entrypoint script
COPY docker-entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# Expose port
EXPOSE 8000

# Use entrypoint script
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
