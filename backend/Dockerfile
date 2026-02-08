FROM python:3.11-slim

WORKDIR /app

# System dependencies
# Added libffi-dev and python3-dev for ansible-core compilation on RHEL 9.4
# Added libkrb5-dev for gssapi (SSO support)
# Added WeasyPrint dependencies (cairo, pango, gdk-pixbuf)
# Added curl and wget for downloading binaries (Nuclei, Trivy)
RUN apt-get update && apt-get install -y \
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
    && rm -rf /var/lib/apt/lists/*

# Install Trivy - vulnerability scanner for containers and OS packages
RUN TRIVY_VERSION=$(curl -sSfL https://api.github.com/repos/aquasecurity/trivy/releases/latest | grep tag_name | sed -E 's/.*"v([^"]+)".*/\1/') && \
    wget -qO /tmp/trivy.tar.gz "https://github.com/aquasecurity/trivy/releases/download/v${TRIVY_VERSION}/trivy_${TRIVY_VERSION}_Linux-64bit.tar.gz" && \
    tar -xzf /tmp/trivy.tar.gz -C /tmp && \
    mv /tmp/trivy /usr/local/bin/trivy && \
    chmod +x /usr/local/bin/trivy && \
    rm -f /tmp/trivy.tar.gz && \
    trivy --version

# Install Nuclei - OS/network active vulnerability scanner
RUN apt-get update && apt-get install -y unzip && rm -rf /var/lib/apt/lists/* && \
    NUCLEI_VERSION="3.6.2" && \
    wget -q --no-check-certificate -O /tmp/nuclei.zip "https://github.com/projectdiscovery/nuclei/releases/download/v${NUCLEI_VERSION}/nuclei_${NUCLEI_VERSION}_linux_amd64.zip" && \
    unzip -q /tmp/nuclei.zip -d /tmp/nuclei_extract && \
    mv /tmp/nuclei_extract/nuclei /usr/local/bin/nuclei && \
    chmod +x /usr/local/bin/nuclei && \
    rm -rf /tmp/nuclei.zip /tmp/nuclei_extract && \
    /usr/local/bin/nuclei -version

# Python dependencies
COPY requirements.txt .
# Install dependencies with RHEL 9.4 compatible versions
RUN pip install --no-cache-dir --upgrade pip setuptools wheel && \
    pip install --no-cache-dir -r requirements.txt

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

