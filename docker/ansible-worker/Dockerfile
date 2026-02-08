FROM python:3.11-slim

WORKDIR /app

# Install system dependencies for RHEL 9.4 compatibility
RUN apt-get update && apt-get install -y \
    gcc \
    python3-dev \
    libffi-dev \
    openssh-client \
    sshpass \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create .ssh directory for SSH keys (will be mounted from host)
RUN mkdir -p /root/.ssh && chmod 700 /root/.ssh

# Install Python dependencies including ansible-core (RHEL 9.4 compatible)
RUN pip install --no-cache-dir \
    fastapi \
    uvicorn \
    ansible-core==2.14.10 \
    ansible-runner==2.3.4 \
    cryptography==41.0.7 \
    httpx==0.24.1

# Install ansible.posix collection for authorized_key module
RUN ansible-galaxy collection install ansible.posix

# Copy worker code
COPY ansible_worker.py .

EXPOSE 8080

CMD ["uvicorn", "ansible_worker:app", "--host", "0.0.0.0", "--port", "8080"]

