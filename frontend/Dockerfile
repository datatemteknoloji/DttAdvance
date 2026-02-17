FROM node:20-alpine

WORKDIR /app

# Build arguments for offline support
ARG OFFLINE_BUILD=false
ARG NPM_CACHE_DIR=.npm-cache
ARG OFFLINE_DEPS_DIR=/tmp/offline-deps

# Copy package files
COPY package*.json ./

# Copy npm cache directory to build context (if exists)
# Note: Build context is already frontend/, so we copy from .npm-cache/ (not frontend/.npm-cache/)
# The offline_install.sh script ensures frontend/.npm-cache exists before building
COPY ${NPM_CACHE_DIR} /tmp/npm-cache-build

# Install dependencies
# If offline: Copy node_modules from build context (REQUIRED - no fallback to npm install)
# If online: Run npm install
RUN if [ "$OFFLINE_BUILD" = "true" ]; then \
        echo "Offline mode: Copying node_modules from cache..." && \
        if [ -d "/tmp/npm-cache-build/node_modules" ] && [ "$(ls -A /tmp/npm-cache-build/node_modules 2>/dev/null)" ]; then \
            cp -r /tmp/npm-cache-build/node_modules . && \
            echo "node_modules copied successfully" && \
            npm rebuild || echo "Warning: npm rebuild failed, continuing..."; \
        else \
            echo "ERROR: Offline build mode requires node_modules in cache, but cache is empty!" && \
            echo "Please ensure npm-packages/node_modules exists in the offline package." && \
            echo "Run: ./scripts/create_offline_dependencies.sh to regenerate the offline package." && \
            exit 1; \
        fi && \
        rm -rf /tmp/npm-cache-build; \
    else \
        echo "Online mode: Installing npm packages from registry..." && \
        npm install; \
    fi

# Copy source code
COPY . .

# Copy entrypoint script
COPY docker-entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

# Expose port
EXPOSE 3000

# Use entrypoint script for dynamic memory detection
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
