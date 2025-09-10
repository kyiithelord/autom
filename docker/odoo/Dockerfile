FROM python:3.11-slim

# Set environment variables
ENV ODOO_VERSION=16.0
ENV ODOO_RC=/etc/odoo/odoo.conf

# Install system dependencies with retry and network fixes
RUN apt-get update --fix-missing && \
    apt-get install -y --no-install-recommends \
    wget \
    gnupg2 \
    postgresql-client \
    libpq-dev \
    libxml2-dev \
    libxslt1-dev \
    libldap2-dev \
    libsasl2-dev \
    libtiff5-dev \
    libjpeg62-turbo-dev \
    libopenjp2-7-dev \
    zlib1g-dev \
    libfreetype6-dev \
    liblcms2-dev \
    libwebp-dev \
    libharfbuzz-dev \
    libfribidi-dev \
    libxcb1-dev \
    libffi-dev \
    libssl-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Create odoo user
RUN useradd -ms /bin/bash odoo

# Install Odoo
RUN wget -O- https://nightly.odoo.com/odoo.key | gpg --dearmor -o /usr/share/keyrings/odoo-archive-keyring.gpg
RUN echo 'deb [signed-by=/usr/share/keyrings/odoo-archive-keyring.gpg] https://nightly.odoo.com/16.0/nightly/deb/ ./' | tee /etc/apt/sources.list.d/odoo.list
RUN apt-get update && apt-get install -y odoo && rm -rf /var/lib/apt/lists/*

# Create directories
RUN mkdir -p /mnt/extra-addons /var/lib/odoo /etc/odoo

# Copy configuration
COPY odoo.conf /etc/odoo/odoo.conf

# Set permissions
RUN chown -R odoo:odoo /var/lib/odoo /mnt/extra-addons /etc/odoo

# Switch to odoo user
USER odoo

# Expose port
EXPOSE 8069

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8069/web/health || exit 1

# Start Odoo
CMD ["/usr/bin/odoo", "--config=/etc/odoo/odoo.conf"]
