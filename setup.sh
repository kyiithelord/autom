#!/bin/bash

# Odoo Platform Setup Script
# This script sets up the complete Odoo.sh-like platform

set -e

echo "🚀 Setting up Odoo Platform..."

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored output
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

# Check if Docker is installed
check_docker() {
    print_status "Checking Docker installation..."
    if ! command -v docker &> /dev/null; then
        print_error "Docker is not installed. Please install Docker first."
        exit 1
    fi
    
    if ! command -v docker-compose &> /dev/null; then
        print_error "Docker Compose is not installed. Please install Docker Compose first."
        exit 1
    fi
    
    print_success "Docker and Docker Compose are installed"
}

# Check if required ports are available
check_ports() {
    print_status "Checking if required ports are available..."
    
    ports=(80 443 8000 3000 9090 5432 6379)
    for port in "${ports[@]}"; do
        if lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
            print_warning "Port $port is already in use. You may need to stop the service using this port."
        else
            print_success "Port $port is available"
        fi
    done
}

# Create necessary directories
create_directories() {
    print_status "Creating necessary directories..."
    
    mkdir -p projects logs ssl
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
        print_warning "Created .env file from template. Please update with your actual values:"
        print_warning "- GITHUB_TOKEN: Your GitHub personal access token"
        print_warning "- JWT_SECRET_KEY: A secure random string for JWT tokens"
        print_warning "- GITHUB_WEBHOOK_SECRET: A secret for GitHub webhooks"
    else
        print_success "Environment file already exists"
    fi
}

# Build Docker images
build_images() {
    print_status "Building Docker images..."
    
    # Build dashboard image with retry
    print_status "Building dashboard image..."
    if ! docker build --no-cache -t odoo-platform-dashboard ./dashboard; then
        print_warning "First build failed, retrying with network fixes..."
        docker build --network=host -t odoo-platform-dashboard ./dashboard
    fi
    
    # Build CI/CD worker image with retry
    print_status "Building CI/CD worker image..."
    if ! docker build --no-cache -t odoo-platform-cicd ./cicd; then
        print_warning "First build failed, retrying with network fixes..."
        docker build --network=host -t odoo-platform-cicd ./cicd
    fi
    
    print_success "Docker images built successfully"
}

# Start services
start_services() {
    print_status "Starting services..."
    
    # Start with docker-compose
    docker-compose up -d
    
    print_success "Services started"
}

# Wait for services to be ready
wait_for_services() {
    print_status "Waiting for services to be ready..."
    
    # Wait for PostgreSQL
    print_status "Waiting for PostgreSQL..."
    timeout=60
    while ! docker-compose exec postgres pg_isready -U odoo >/dev/null 2>&1; do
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
    while ! docker-compose exec redis redis-cli ping >/dev/null 2>&1; do
        sleep 2
        timeout=$((timeout - 2))
        if [ $timeout -le 0 ]; then
            print_error "Redis failed to start within 30 seconds"
            exit 1
        fi
    done
    print_success "Redis is ready"
    
    # Wait for Dashboard
    print_status "Waiting for Dashboard..."
    timeout=60
    while ! curl -f http://localhost:8000/health >/dev/null 2>&1; do
        sleep 2
        timeout=$((timeout - 2))
        if [ $timeout -le 0 ]; then
            print_error "Dashboard failed to start within 60 seconds"
            exit 1
        fi
    done
    print_success "Dashboard is ready"
}

# Display access information
show_access_info() {
    print_success "🎉 Odoo Platform setup completed successfully!"
    echo ""
    echo "📊 Access Information:"
    echo "  Dashboard:     https://localhost:8000"
    echo "  Grafana:       http://localhost:3000 (admin/admin)"
    echo "  Prometheus:    http://localhost:9090"
    echo "  Logs:          http://localhost:8002"
    echo ""
    echo "🔧 Management Commands:"
    echo "  View logs:     docker-compose logs -f"
    echo "  Stop services: docker-compose down"
    echo "  Restart:       docker-compose restart"
    echo "  Update:        docker-compose pull && docker-compose up -d"
    echo ""
    echo "📝 Next Steps:"
    echo "  1. Update .env file with your GitHub token and secrets"
    echo "  2. Access the dashboard and create your first project"
    echo "  3. Configure GitHub webhooks for your repositories"
    echo "  4. Set up monitoring dashboards in Grafana"
    echo ""
    echo "⚠️  Important:"
    echo "  - Default admin user: admin@odoo-platform.com / admin"
    echo "  - Change default passwords in production"
    echo "  - Configure proper SSL certificates for production use"
}

# Main setup function
main() {
    echo "🔧 Odoo Platform Setup"
    echo "======================"
    echo ""
    
    check_docker
    check_ports
    create_directories
    setup_ssl
    setup_environment
    build_images
    start_services
    wait_for_services
    show_access_info
}

# Run main function
main "$@"
