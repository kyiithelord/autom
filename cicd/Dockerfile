FROM python:3.11-slim

# Install system dependencies with retry and network fixes
RUN apt-get update --fix-missing && \
    apt-get install -y --no-install-recommends \
    git \
    curl \
    jq \
    postgresql-client \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Create app directory
WORKDIR /app

# Copy application code
COPY . .

# Make scripts executable
RUN chmod +x scripts/*.sh

# Create necessary directories
RUN mkdir -p /app/projects /app/logs /app/builds

# Set environment variables
ENV PYTHONPATH=/app
ENV DOCKER_BUILDKIT=1

# Expose port for webhook
EXPOSE 8080

# Start the CI/CD worker
CMD ["python", "main.py"]
