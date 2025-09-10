#!/bin/bash

# Port-Conflict Fixed Setup Script for Odoo Platform
# Uses alternative ports to avoid conflicts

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

# Check for port conflicts
check_ports() {
    print_status "Checking for port conflicts..."
    
    local ports=(5432 6379 8000 8080 80 443)
    local conflicts=()
    
    for port in "${ports[@]}"; do
        if lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
            conflicts+=($port)
            print_warning "Port $port is already in use"
        else
            print_success "Port $port is available"
        fi
    done
    
    if [ ${#conflicts[@]} -gt 0 ]; then
        print_warning "Found ${#conflicts[@]} port conflicts. Using alternative ports."
        return 1
    fi
    return 0
}

# Create docker-compose with alternative ports
create_docker_compose_alternative() {
    print_status "Creating docker-compose with alternative ports..."
    
    cat > docker-compose-alternative.yml << 'EOF'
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
      - "5433:5432"  # Alternative port
    networks:
      - odoo_network
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U odoo"]
      interval: 10s
      timeout: 5s
      retries: 5

  # Redis for caching and sessions
  redis:
    image: redis:7-alpine
    ports:
      - "6380:6379"  # Alternative port
    networks:
      - odoo_network
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5

  # Management Dashboard
  dashboard:
    image: python:3.11-slim
    ports:
      - "8001:8000"  # Alternative port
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
      sh -c "pip install --no-cache-dir -r requirements.txt && 
             python main.py"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    networks:
      - odoo_network
    restart: unless-stopped

  # CI/CD Worker
  cicd-worker:
    image: python:3.11-slim
    ports:
      - "8081:8080"  # Alternative port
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
      sh -c "pip install --no-cache-dir -r requirements.txt && 
             python main.py"
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    networks:
      - odoo_network
    restart: unless-stopped

  # Reverse Proxy (Nginx)
  nginx:
    image: nginx:alpine
    ports:
      - "8082:80"    # Alternative port for HTTP
      - "8443:443"   # Alternative port for HTTPS
    volumes:
      - ./config/nginx/nginx.conf:/etc/nginx/nginx.conf
      - ./config/nginx/conf.d:/etc/nginx/conf.d
      - ./ssl:/etc/nginx/ssl
      - ./projects:/var/www/projects
    depends_on:
      - dashboard
    networks:
      - odoo_network
    restart: unless-stopped

volumes:
  postgres_data:

networks:
  odoo_network:
    driver: bridge
EOF

    print_success "Created docker-compose with alternative ports"
}

# Update environment file for alternative ports
update_environment() {
    print_status "Updating environment file for alternative ports..."
    
    # Update .env file with alternative ports
    if [ -f ".env" ]; then
        sed -i 's/DATABASE_URL=postgresql:\/\/odoo:odoo_password@localhost:5432\/odoo_platform/DATABASE_URL=postgresql:\/\/odoo:odoo_password@localhost:5433\/odoo_platform/' .env
        sed -i 's/REDIS_URL=redis:\/\/localhost:6379/REDIS_URL=redis:\/\/localhost:6380/' .env
        print_success "Updated .env file with alternative ports"
    fi
}

# Start services
start_services() {
    print_status "Starting services with alternative ports..."
    
    # Stop any existing containers first
    docker compose -f docker-compose-alternative.yml down 2>/dev/null || true
    
    # Start services
    docker compose -f docker-compose-alternative.yml up -d
    
    print_success "Services started with alternative ports"
}

# Wait for services to be ready
wait_for_services() {
    print_status "Waiting for services to be ready..."
    
    # Wait for PostgreSQL
    print_status "Waiting for PostgreSQL..."
    timeout=120
    while ! docker compose -f docker-compose-alternative.yml exec postgres pg_isready -U odoo >/dev/null 2>&1; do
        sleep 5
        timeout=$((timeout - 5))
        if [ $timeout -le 0 ]; then
            print_error "PostgreSQL failed to start within 120 seconds"
            print_status "Checking logs..."
            docker compose -f docker-compose-alternative.yml logs postgres
            exit 1
        fi
        echo -n "."
    done
    echo ""
    print_success "PostgreSQL is ready"
    
    # Wait for Redis
    print_status "Waiting for Redis..."
    timeout=60
    while ! docker compose -f docker-compose-alternative.yml exec redis redis-cli ping >/dev/null 2>&1; do
        sleep 2
        timeout=$((timeout - 2))
        if [ $timeout -le 0 ]; then
            print_error "Redis failed to start within 60 seconds"
            print_status "Checking logs..."
            docker compose -f docker-compose-alternative.yml logs redis
            exit 1
        fi
        echo -n "."
    done
    echo ""
    print_success "Redis is ready"
    
    # Wait for Python services to install dependencies
    print_status "Installing Python dependencies (this may take 2-3 minutes)..."
    sleep 30
    
    # Check if dashboard is responding
    print_status "Checking dashboard..."
    timeout=120
    while ! curl -f http://localhost:8001/health >/dev/null 2>&1; do
        sleep 5
        timeout=$((timeout - 5))
        if [ $timeout -le 0 ]; then
            print_warning "Dashboard not responding, checking logs..."
            docker compose -f docker-compose-alternative.yml logs dashboard
            break
        fi
        echo -n "."
    done
    echo ""
    print_success "Services are ready"
}

# Test the system
test_system() {
    print_status "Testing system components..."
    
    # Test database
    if docker compose -f docker-compose-alternative.yml exec postgres psql -U odoo -d odoo_platform -c "SELECT 1;" >/dev/null 2>&1; then
        print_success "✅ Database: OK"
    else
        print_error "❌ Database: FAILED"
    fi
    
    # Test Redis
    if docker compose -f docker-compose-alternative.yml exec redis redis-cli ping >/dev/null 2>&1; then
        print_success "✅ Redis: OK"
    else
        print_error "❌ Redis: FAILED"
    fi
    
    # Test Dashboard
    if curl -f http://localhost:8001/health >/dev/null 2>&1; then
        print_success "✅ Dashboard: OK"
    else
        print_warning "⚠️  Dashboard: Not responding yet"
    fi
    
    # Test CI/CD Worker
    if curl -f http://localhost:8081/health >/dev/null 2>&1; then
        print_success "✅ CI/CD Worker: OK"
    else
        print_warning "⚠️  CI/CD Worker: Not responding yet"
    fi
}

# Display access information
show_access_info() {
    print_success "🎉 Odoo Platform setup completed successfully!"
    echo ""
    echo "📊 Access Information (Alternative Ports):"
    echo "  Dashboard:     http://localhost:8001"
    echo "  API Docs:      http://localhost:8001/docs"
    echo "  Health Check:  http://localhost:8001/health"
    echo "  CI/CD Worker:  http://localhost:8081"
    echo "  Nginx:         http://localhost:8082"
    echo ""
    echo "🔧 Management Commands:"
    echo "  View logs:     docker compose -f docker-compose-alternative.yml logs -f"
    echo "  Stop services: docker compose -f docker-compose-alternative.yml down"
    echo "  Restart:       docker compose -f docker-compose-alternative.yml restart"
    echo "  Status:        docker compose -f docker-compose-alternative.yml ps"
    echo ""
    echo "📝 Next Steps:"
    echo "  1. Update .env file with your GitHub token"
    echo "  2. Access the dashboard at http://localhost:8001"
    echo "  3. Test the API at http://localhost:8001/docs"
    echo "  4. Create your first project"
    echo ""
    echo "⚠️  Important:"
    echo "  - Using alternative ports to avoid conflicts"
    echo "  - Default admin user: admin@odoo-platform.com / admin"
    echo "  - Change default passwords in production"
}

# Main setup function
main() {
    echo "🔧 Odoo Platform Setup (Alternative Ports)"
    echo "=========================================="
    echo ""
    
    check_ports
    create_docker_compose_alternative
    update_environment
    start_services
    wait_for_services
    test_system
    show_access_info
}

# Run main function
main "$@"
