#!/bin/bash

# Simple Setup Script for Odoo Platform
# This version uses pre-built images to avoid network issues

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

print_status() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Create necessary directories
create_directories() {
    print_status "Creating necessary directories..."
    
    mkdir -p projects logs ssl backups
    mkdir -p config/nginx/conf.d
    mkdir -p config/postgres
    mkdir -p config/prometheus
    mkdir -p config/grafana/provisioning/{datasources,dashboards}
    mkdir -p monitoring security
    
    print_success "Directories created"
}

# Generate SSL certificates
setup_ssl() {
    print_status "Setting up SSL certificates..."
    
    if [ ! -f "ssl/cert.pem" ] || [ ! -f "ssl/key.pem" ]; then
        ./ssl/setup_ssl.sh
        print_success "SSL certificates generated"
    else
        print_success "SSL certificates already exist"
    fi
}

# Create environment file
setup_environment() {
    print_status "Setting up environment configuration..."
    
    if [ ! -f ".env" ]; then
        cp env.example .env
        
        # Generate secure secrets
        JWT_SECRET=$(openssl rand -hex 32)
        WEBHOOK_SECRET=$(openssl rand -hex 16)
        
        # Update .env with generated secrets
        sed -i "s/your_jwt_secret_key_here/$JWT_SECRET/" .env
        sed -i "s/your_webhook_secret_here/$WEBHOOK_SECRET/" .env
        
        print_warning "Created .env file with generated secrets"
        print_warning "Please update GITHUB_TOKEN with your actual GitHub token"
    else
        print_success "Environment file already exists"
    fi
}

# Use pre-built images instead of building
use_prebuilt_images() {
    print_status "Using pre-built images to avoid network issues..."
    
    # Create a simplified docker-compose that uses base images
    cat > docker-compose-simple.yml << 'EOF'
version: '3.8'

services:
  # PostgreSQL Database
  postgres:
    image: postgres:15
    environment:
      POSTGRES_DB: odoo_platform
      POSTGRES_USER: odoo
      POSTGRES_PASSWORD: odoo_password
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./config/postgres/init.sql:/docker-entrypoint-initdb.d/init.sql
    ports:
      - "5432:5432"
    networks:
      - odoo_network

  # Redis for caching and sessions
  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    networks:
      - odoo_network

  # Management Dashboard (using Python base image)
  dashboard:
    image: python:3.11-slim
    ports:
      - "8000:8000"
    environment:
      - DATABASE_URL=postgresql://odoo:odoo_password@postgres:5432/odoo_platform
      - REDIS_URL=redis://redis:6379
      - GITHUB_WEBHOOK_SECRET=${GITHUB_WEBHOOK_SECRET}
      - JWT_SECRET_KEY=${JWT_SECRET_KEY}
    volumes:
      - ./dashboard:/app
      - ./projects:/app/projects
      - ./logs:/app/logs
    working_dir: /app
    command: >
      sh -c "pip install -r requirements.txt && 
             python main.py"
    depends_on:
      - postgres
      - redis
    networks:
      - odoo_network

  # CI/CD Worker (using Python base image)
  cicd-worker:
    image: python:3.11-slim
    ports:
      - "8080:8080"
    environment:
      - DATABASE_URL=postgresql://odoo:odoo_password@postgres:5432/odoo_platform
      - REDIS_URL=redis://redis:6379
      - GITHUB_TOKEN=${GITHUB_TOKEN}
      - DOCKER_REGISTRY=${DOCKER_REGISTRY}
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
      - ./cicd:/app
      - ./projects:/app/projects
      - ./logs:/app/logs
    working_dir: /app
    command: >
      sh -c "pip install -r requirements.txt && 
             python main.py"
    depends_on:
      - postgres
      - redis
    networks:
      - odoo_network

  # Reverse Proxy (Nginx)
  nginx:
    image: nginx:alpine
    ports:
      - "80:80"
      - "443:443"
    volumes:
      - ./config/nginx/nginx.conf:/etc/nginx/nginx.conf
      - ./config/nginx/conf.d:/etc/nginx/conf.d
      - ./ssl:/etc/nginx/ssl
      - ./projects:/var/www/projects
    depends_on:
      - dashboard
    networks:
      - odoo_network

volumes:
  postgres_data:

networks:
  odoo_network:
    driver: bridge
EOF

    print_success "Created simplified docker-compose configuration"
}

# Start services
start_services() {
    print_status "Starting services with simplified configuration..."
    
    # Use the simplified docker-compose
    docker-compose -f docker-compose-simple.yml up -d
    
    print_success "Services started"
}

# Wait for services to be ready
wait_for_services() {
    print_status "Waiting for services to be ready..."
    
    # Wait for PostgreSQL
    print_status "Waiting for PostgreSQL..."
    timeout=60
    while ! docker-compose -f docker-compose-simple.yml exec postgres pg_isready -U odoo >/dev/null 2>&1; do
        sleep 2
        timeout=$((timeout - 2))
        if [ $timeout -le 0 ]; then
            print_error "PostgreSQL failed to start within 60 seconds"
            exit 1
        fi
    done
    print_success "PostgreSQL is ready"
    
    # Wait for Redis
    print_status "Waiting for Redis..."
    timeout=30
    while ! docker-compose -f docker-compose-simple.yml exec redis redis-cli ping >/dev/null 2>&1; do
        sleep 2
        timeout=$((timeout - 2))
        if [ $timeout -le 0 ]; then
            print_error "Redis failed to start within 30 seconds"
            exit 1
        fi
    done
    print_success "Redis is ready"
    
    # Wait a bit more for Python services to install dependencies
    print_status "Installing Python dependencies (this may take a few minutes)..."
    sleep 30
    
    print_success "Services are ready"
}

# Display access information
show_access_info() {
    print_success "🎉 Odoo Platform setup completed successfully!"
    echo ""
    echo "📊 Access Information:"
    echo "  Dashboard:     http://localhost:8000"
    echo "  API Docs:      http://localhost:8000/docs"
    echo ""
    echo "🔧 Management Commands:"
    echo "  View logs:     docker-compose -f docker-compose-simple.yml logs -f"
    echo "  Stop services: docker-compose -f docker-compose-simple.yml down"
    echo "  Restart:       docker-compose -f docker-compose-simple.yml restart"
    echo ""
    echo "📝 Next Steps:"
    echo "  1. Update .env file with your GitHub token"
    echo "  2. Access the dashboard at http://localhost:8000"
    echo "  3. Create your first project"
    echo ""
    echo "⚠️  Important:"
    echo "  - Default admin user: admin@odoo-platform.com / admin"
    echo "  - Change default passwords in production"
    echo "  - This setup uses HTTP (not HTTPS) for simplicity"
}

# Main setup function
main() {
    echo "🔧 Odoo Platform Simple Setup"
    echo "============================="
    echo ""
    
    create_directories
    setup_ssl
    setup_environment
    use_prebuilt_images
    start_services
    wait_for_services
    show_access_info
}

# Run main function
main "$@"
