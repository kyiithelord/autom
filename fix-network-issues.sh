#!/bin/bash

# Fix Network Issues Script
# This script helps resolve Docker build network issues

set -e

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m'

print_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

# Clean up failed builds
cleanup_failed_builds() {
    print_info "Cleaning up failed Docker builds..."
    
    # Remove failed containers
    docker container prune -f
    
    # Remove unused images
    docker image prune -f
    
    # Remove unused networks
    docker network prune -f
    
    # Remove unused volumes
    docker volume prune -f
    
    print_success "Cleanup completed"
}

# Configure Docker to use different DNS
configure_docker_dns() {
    print_info "Configuring Docker DNS settings..."
    
    # Create or update Docker daemon config
    sudo mkdir -p /etc/docker
    cat << 'EOF' | sudo tee /etc/docker/daemon.json
{
    "dns": ["8.8.8.8", "8.8.4.4", "1.1.1.1"],
    "registry-mirrors": [
        "https://mirror.gcr.io",
        "https://dockerhub.azk8s.cn"
    ]
}
EOF

    print_success "Docker DNS configured"
    print_warning "You may need to restart Docker: sudo systemctl restart docker"
}

# Try building with different network settings
build_with_network_fixes() {
    print_info "Building with network fixes..."
    
    # Build with host network
    print_info "Building dashboard with host network..."
    docker build --network=host -t odoo-platform-dashboard ./dashboard || {
        print_warning "Host network build failed, trying with different approach..."
        
        # Try building with different base image
        print_info "Trying with different base image..."
        sed -i 's/FROM python:3.11-slim/FROM python:3.11-alpine/' ./dashboard/Dockerfile
        docker build -t odoo-platform-dashboard ./dashboard
    }
    
    print_info "Building CI/CD worker with host network..."
    docker build --network=host -t odoo-platform-cicd ./cicd || {
        print_warning "Host network build failed, trying with different approach..."
        
        # Try building with different base image
        print_info "Trying with different base image..."
        sed -i 's/FROM python:3.11-slim/FROM python:3.11-alpine/' ./cicd/Dockerfile
        docker build -t odoo-platform-cicd ./cicd
    }
    
    print_success "Builds completed"
}

# Alternative: Use pre-built images
use_prebuilt_alternative() {
    print_info "Setting up alternative with pre-built images..."
    
    # Use the simple setup script
    ./setup-simple.sh
    
    print_success "Alternative setup completed"
}

# Main function
main() {
    echo "🔧 Docker Network Issues Fix"
    echo "============================"
    echo ""
    
    echo "Choose an option:"
    echo "1. Clean up failed builds and try again"
    echo "2. Configure Docker DNS and retry"
    echo "3. Build with network fixes"
    echo "4. Use pre-built images (recommended)"
    echo "5. All of the above"
    
    read -p "Enter your choice (1-5): " choice
    
    case $choice in
        1)
            cleanup_failed_builds
            ;;
        2)
            configure_docker_dns
            ;;
        3)
            build_with_network_fixes
            ;;
        4)
            use_prebuilt_alternative
            ;;
        5)
            cleanup_failed_builds
            configure_docker_dns
            build_with_network_fixes
            ;;
        *)
            print_warning "Invalid choice. Using pre-built images..."
            use_prebuilt_alternative
            ;;
    esac
}

# Run main function
main "$@"
