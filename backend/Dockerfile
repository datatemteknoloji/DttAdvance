FROM python:3.11-slim

WORKDIR /app

# Build arguments for offline support
ARG OFFLINE_BUILD=false
ARG PIP_CACHE_DIR=.pip-cache
ARG OFFLINE_DEPS_DIR=binaries

# System dependencies
# Added libffi-dev and python3-dev for ansible-core compilation on RHEL 9.4
# Added libkrb5-dev for gssapi (SSO support) - includes krb5-config command
# Added WeasyPrint dependencies (cairo, pango, gdk-pixbuf)
# Added curl and wget for downloading binaries (Nuclei, Trivy)
# If offline: Use apt-get update with local cache (works offline, no internet needed)
# If online: Update and install packages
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
            curl \
            wget \
            unzip \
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
            curl \
            wget \
            unzip \
            && rm -rf /var/lib/apt/lists/*; \
    fi

# Copy binaries directory to build context (if exists)
# Note: Build context is already backend/, so we copy from binaries/ (not backend/binaries/)
# The offline_install.sh script ensures backend/binaries exists before building
COPY binaries /tmp/binaries-build

# Install Trivy and Nuclei
# If offline: Copy from binaries directory in build context
# If online: Download from internet
RUN if [ "$OFFLINE_BUILD" = "true" ]; then \
        echo "Offline mode: Copying Trivy and Nuclei from binaries..." && \
        if [ -f "/tmp/binaries-build/trivy.tar.gz" ]; then \
            tar -xzf /tmp/binaries-build/trivy.tar.gz -C /tmp && \
            mv /tmp/trivy /usr/local/bin/trivy && \
            chmod +x /usr/local/bin/trivy && \
            trivy --version || echo "Warning: Trivy binary not found or invalid"; \
        else \
            echo "Warning: Trivy binary not found in offline package"; \
        fi && \
        if [ -f "/tmp/binaries-build/nuclei.zip" ]; then \
            unzip -o -q /tmp/binaries-build/nuclei.zip -d /tmp/nuclei_extract && \
            mv /tmp/nuclei_extract/nuclei /usr/local/bin/nuclei && \
            chmod +x /usr/local/bin/nuclei && \
            /usr/local/bin/nuclei -version || echo "Warning: Nuclei binary not found or invalid"; \
        else \
            echo "Warning: Nuclei binary not found in offline package"; \
        fi && \
        rm -rf /tmp/binaries-build; \
    else \
        echo "Online mode: Downloading Trivy and Nuclei from internet..." && \
        TRIVY_VERSION=$(curl -sSfL https://api.github.com/repos/aquasecurity/trivy/releases/latest | grep tag_name | sed -E 's/.*"v([^"]+)".*/\1/') && \
        wget -qO /tmp/trivy.tar.gz "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" && \
        tar -xzf /tmp/trivy.tar.gz -C /tmp && \
        mv /tmp/trivy /usr/local/bin/trivy && \
        chmod +x /usr/local/bin/trivy && \
        rm -f /tmp/trivy.tar.gz && \
        trivy --version && \
        NUCLEI_VERSION="3.6.2" && \
        wget -q --no-check-certificate -O /tmp/nuclei.zip "https://github.com/projectdiscovery/nuclei/releases/download/v${NUCLEI_VERSION}/nuclei_${NUCLEI_VERSION}_linux_amd64.zip" && \
        unzip -q /tmp/nuclei.zip -d /tmp/nuclei_extract && \
        mv /tmp/nuclei_extract/nuclei /usr/local/bin/nuclei && \
        chmod +x /usr/local/bin/nuclei && \
        rm -rf /tmp/nuclei.zip /tmp/nuclei_extract && \
        /usr/local/bin/nuclei -version; \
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
