#!/bin/bash

# Quick start script for Odoo Platform
# This script provides quick commands to manage the platform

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

# Function to show help
show_help() {
    echo "Odoo Platform Management Script"
    echo "==============================="
    echo ""
    echo "Usage: $0 [COMMAND]"
    echo ""
    echo "Commands:"
    echo "  start       Start all services"
    echo "  stop        Stop all services"
    echo "  restart     Restart all services"
    echo "  status      Show service status"
    echo "  logs        Show logs (use -f for follow)"
    echo "  shell       Open shell in dashboard container"
    echo "  db          Open PostgreSQL shell"
    echo "  redis       Open Redis CLI"
    echo "  backup      Create database backup"
    echo "  restore     Restore database from backup"
    echo "  update      Update and restart services"
    echo "  clean       Clean up unused containers and images"
    echo "  help        Show this help message"
    echo ""
    echo "Examples:"
    echo "  $0 start"
    echo "  $0 logs -f"
    echo "  $0 shell"
    echo "  $0 backup"
}

# Start services
start_services() {
    print_info "Starting Odoo Platform services..."
    docker-compose up -d
    print_success "Services started"
}

# Stop services
stop_services() {
    print_info "Stopping Odoo Platform services..."
    docker-compose down
    print_success "Services stopped"
}

# Restart services
restart_services() {
    print_info "Restarting Odoo Platform services..."
    docker-compose restart
    print_success "Services restarted"
}

# Show status
show_status() {
    print_info "Service status:"
    docker-compose ps
    echo ""
    print_info "Resource usage:"
    docker stats --no-stream
}

# Show logs
show_logs() {
    if [ "$1" = "-f" ]; then
        docker-compose logs -f
    else
        docker-compose logs --tail=100
    fi
}

# Open shell
open_shell() {
    print_info "Opening shell in dashboard container..."
    docker-compose exec dashboard /bin/bash
}

# Open database shell
open_db_shell() {
    print_info "Opening PostgreSQL shell..."
    docker-compose exec postgres psql -U odoo -d odoo_platform
}

# Open Redis CLI
open_redis_cli() {
    print_info "Opening Redis CLI..."
    docker-compose exec redis redis-cli
}

# Create backup
create_backup() {
    print_info "Creating database backup..."
    timestamp=$(date +"%Y%m%d_%H%M%S")
    backup_file="backup_${timestamp}.sql"
    
    docker-compose exec postgres pg_dump -U odoo odoo_platform > "backups/${backup_file}"
    print_success "Backup created: backups/${backup_file}"
}

# Restore backup
restore_backup() {
    if [ -z "$1" ]; then
        print_warning "Please specify backup file: $0 restore <backup_file>"
        exit 1
    fi
    
    if [ ! -f "backups/$1" ]; then
        print_warning "Backup file not found: backups/$1"
        exit 1
    fi
    
    print_info "Restoring database from backup: $1"
    docker-compose exec -T postgres psql -U odoo -d odoo_platform < "backups/$1"
    print_success "Database restored from backup"
}

# Update services
update_services() {
    print_info "Updating services..."
    docker-compose pull
    docker-compose up -d
    print_success "Services updated"
}

# Clean up
clean_up() {
    print_info "Cleaning up unused containers and images..."
    docker system prune -f
    docker image prune -f
    print_success "Cleanup completed"
}

# Main script logic
case "$1" in
    start)
        start_services
        ;;
    stop)
        stop_services
        ;;
    restart)
        restart_services
        ;;
    status)
        show_status
        ;;
    logs)
        show_logs "$2"
        ;;
    shell)
        open_shell
        ;;
    db)
        open_db_shell
        ;;
    redis)
        open_redis_cli
        ;;
    backup)
        mkdir -p backups
        create_backup
        ;;
    restore)
        restore_backup "$2"
        ;;
    update)
        update_services
        ;;
    clean)
        clean_up
        ;;
    help|--help|-h)
        show_help
        ;;
    *)
        print_warning "Unknown command: $1"
        echo ""
        show_help
        exit 1
        ;;
esac
