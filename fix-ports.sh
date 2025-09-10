#!/bin/bash

# Port Conflict Fixer
# Helps resolve port conflicts by finding and stopping conflicting services

set -e

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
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

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check what's using specific ports
check_port_usage() {
    local port=$1
    print_info "Checking what's using port $port..."
    
    if lsof -Pi :$port -sTCP:LISTEN -t >/dev/null 2>&1; then
        print_warning "Port $port is in use:"
        lsof -Pi :$port -sTCP:LISTEN
        return 0
    else
        print_success "Port $port is available"
        return 1
    fi
}

# Kill process using specific port
kill_port_process() {
    local port=$1
    print_info "Killing process using port $port..."
    
    local pids=$(lsof -ti :$port)
    if [ -n "$pids" ]; then
        echo "$pids" | xargs kill -9
        print_success "Killed processes using port $port"
    else
        print_warning "No processes found using port $port"
    fi
}

# Stop common services that might conflict
stop_conflicting_services() {
    print_info "Stopping common conflicting services..."
    
    # Stop PostgreSQL if running
    if systemctl is-active --quiet postgresql; then
        print_info "Stopping PostgreSQL service..."
        sudo systemctl stop postgresql
        print_success "PostgreSQL stopped"
    fi
    
    # Stop Redis if running
    if systemctl is-active --quiet redis; then
        print_info "Stopping Redis service..."
        sudo systemctl stop redis
        print_success "Redis stopped"
    fi
    
    # Stop Apache if running
    if systemctl is-active --quiet apache2; then
        print_info "Stopping Apache service..."
        sudo systemctl stop apache2
        print_success "Apache stopped"
    fi
    
    # Stop Nginx if running
    if systemctl is-active --quiet nginx; then
        print_info "Stopping Nginx service..."
        sudo systemctl stop nginx
        print_success "Nginx stopped"
    fi
}

# Check all required ports
check_all_ports() {
    print_info "Checking all required ports..."
    
    local ports=(5432 6379 8000 8080 80 443)
    local conflicts=()
    
    for port in "${ports[@]}"; do
        if check_port_usage $port; then
            conflicts+=($port)
        fi
    done
    
    if [ ${#conflicts[@]} -gt 0 ]; then
        print_warning "Found ${#conflicts[@]} port conflicts: ${conflicts[*]}"
        return 1
    else
        print_success "All ports are available"
        return 0
    fi
}

# Interactive port conflict resolution
interactive_fix() {
    echo ""
    echo "🔧 Port Conflict Resolution"
    echo "=========================="
    echo ""
    echo "Choose an option:"
    echo "1. Check what's using the ports"
    echo "2. Kill processes using conflicting ports"
    echo "3. Stop common conflicting services"
    echo "4. Use alternative ports (recommended)"
    echo "5. Exit"
    echo ""
    
    read -p "Enter your choice (1-5): " choice
    
    case $choice in
        1)
            check_all_ports
            ;;
        2)
            print_warning "This will kill processes using ports 5432, 6379, 8000, 8080, 80, 443"
            read -p "Are you sure? (y/N): " confirm
            if [[ $confirm =~ ^[Yy]$ ]]; then
                kill_port_process 5432
                kill_port_process 6379
                kill_port_process 8000
                kill_port_process 8080
                kill_port_process 80
                kill_port_process 443
            fi
            ;;
        3)
            stop_conflicting_services
            ;;
        4)
            print_info "Using alternative ports setup..."
            ./setup-ports-fixed.sh
            ;;
        5)
            print_info "Exiting..."
            exit 0
            ;;
        *)
            print_error "Invalid choice"
            ;;
    esac
}

# Quick fix for common issues
quick_fix() {
    print_info "Running quick fix for common port conflicts..."
    
    # Stop common services
    stop_conflicting_services
    
    # Kill any remaining processes on our ports
    kill_port_process 5432 2>/dev/null || true
    kill_port_process 6379 2>/dev/null || true
    kill_port_process 8000 2>/dev/null || true
    kill_port_process 8080 2>/dev/null || true
    
    print_success "Quick fix completed"
    
    # Check if ports are now available
    if check_all_ports; then
        print_success "All ports are now available! You can run ./setup-fixed.sh"
    else
        print_warning "Some ports are still in use. Try the alternative ports setup:"
        print_info "Run: ./setup-ports-fixed.sh"
    fi
}

# Main function
main() {
    if [ $# -eq 0 ]; then
        interactive_fix
    else
        case $1 in
            "check")
                check_all_ports
                ;;
            "kill")
                kill_port_process 5432
                kill_port_process 6379
                kill_port_process 8000
                kill_port_process 8080
                ;;
            "stop")
                stop_conflicting_services
                ;;
            "quick")
                quick_fix
                ;;
            "alternative")
                ./setup-ports-fixed.sh
                ;;
            *)
                echo "Usage: $0 [check|kill|stop|quick|alternative]"
                echo "  check       - Check what's using the ports"
                echo "  kill        - Kill processes using the ports"
                echo "  stop        - Stop common conflicting services"
                echo "  quick       - Run quick fix (stop services + kill processes)"
                echo "  alternative - Use alternative ports setup"
                ;;
        esac
    fi
}

# Run main function
main "$@"
