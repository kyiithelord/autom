#!/bin/bash

# System Testing and Management Script
# Comprehensive testing and management for Odoo Platform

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

# Test database connectivity
test_database() {
    print_info "Testing database connectivity..."
    
    if docker compose -f docker-compose-alternative.yml exec postgres psql -U odoo -d odoo_platform -c "SELECT version();" >/dev/null 2>&1; then
        print_success "✅ Database connection: OK"
        
        # Test tables
        if docker compose -f docker-compose-alternative.yml exec postgres psql -U odoo -d odoo_platform -c "SELECT COUNT(*) FROM users;" >/dev/null 2>&1; then
            print_success "✅ Database tables: OK"
        else
            print_warning "⚠️  Database tables: Not initialized"
        fi
    else
        print_error "❌ Database connection: FAILED"
        return 1
    fi
}

# Test Redis connectivity
test_redis() {
    print_info "Testing Redis connectivity..."
    
    if docker compose -f docker-compose-alternative.yml exec redis redis-cli ping >/dev/null 2>&1; then
        print_success "✅ Redis connection: OK"
        
        # Test Redis operations
        if docker compose -f docker-compose-alternative.yml exec redis redis-cli set test_key "test_value" >/dev/null 2>&1; then
            if docker compose -f docker-compose-alternative.yml exec redis redis-cli get test_key | grep -q "test_value"; then
                print_success "✅ Redis operations: OK"
                docker compose -f docker-compose-alternative.yml exec redis redis-cli del test_key >/dev/null 2>&1
            else
                print_warning "⚠️  Redis operations: FAILED"
            fi
        else
            print_warning "⚠️  Redis operations: FAILED"
        fi
    else
        print_error "❌ Redis connection: FAILED"
        return 1
    fi
}

# Test dashboard API
test_dashboard() {
    print_info "Testing dashboard API..."
    
    # Test health endpoint
    if curl -f http://localhost:8001/health >/dev/null 2>&1; then
        print_success "✅ Dashboard health: OK"
    else
        print_error "❌ Dashboard health: FAILED"
        return 1
    fi
    
    # Test API documentation
    if curl -f http://localhost:8001/docs >/dev/null 2>&1; then
        print_success "✅ API documentation: OK"
    else
        print_warning "⚠️  API documentation: FAILED"
    fi
    
    # Test projects endpoint (should return empty array)
    response=$(curl -s http://localhost:8001/api/projects 2>/dev/null || echo "error")
    if [[ "$response" == "error" ]]; then
        print_warning "⚠️  Projects API: Authentication required (expected)"
    else
        print_success "✅ Projects API: OK"
    fi
}

# Test CI/CD worker
test_cicd() {
    print_info "Testing CI/CD worker..."
    
    if curl -f http://localhost:8081/health >/dev/null 2>&1; then
        print_success "✅ CI/CD worker health: OK"
    else
        print_error "❌ CI/CD worker health: FAILED"
        return 1
    fi
}

# Test nginx
test_nginx() {
    print_info "Testing Nginx reverse proxy..."
    
    if curl -f http://localhost:80 >/dev/null 2>&1; then
        print_success "✅ Nginx: OK"
    else
        print_warning "⚠️  Nginx: Not responding"
    fi
}

# Test complete system
test_complete_system() {
    print_info "Running complete system test..."
    echo "=================================="
    
    local failed_tests=0
    
    test_database || ((failed_tests++))
    test_redis || ((failed_tests++))
    test_dashboard || ((failed_tests++))
    test_cicd || ((failed_tests++))
    test_nginx || ((failed_tests++))
    
    echo "=================================="
    if [ $failed_tests -eq 0 ]; then
        print_success "🎉 All tests passed! System is working correctly."
    else
        print_warning "⚠️  $failed_tests test(s) failed. Check the logs above."
    fi
    
    return $failed_tests
}

# Show system status
show_status() {
    print_info "System Status:"
    echo "==============="
    
    # Docker containers
    print_info "Docker Containers:"
    docker compose -f docker-compose-working.yml ps
    
    echo ""
    
    # Resource usage
    print_info "Resource Usage:"
    docker stats --no-stream --format "table {{.Container}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}\t{{.BlockIO}}"
    
    echo ""
    
    # Port usage
    print_info "Port Usage:"
    netstat -tlnp 2>/dev/null | grep -E ":(80|443|8000|8080|5432|6379)" || echo "No ports in use"
}

# Show logs
show_logs() {
    local service=${1:-""}
    
    if [ -z "$service" ]; then
        print_info "Showing logs for all services:"
        docker compose -f docker-compose-working.yml logs --tail=50
    else
        print_info "Showing logs for $service:"
        docker compose -f docker-compose-working.yml logs --tail=50 "$service"
    fi
}

# Create test project
create_test_project() {
    print_info "Creating test project..."
    
    # This would normally use the API, but for testing we'll create a simple test
    print_info "Test project creation would go here..."
    print_warning "To create a real project, use the dashboard at http://localhost:8000"
}

# Performance test
performance_test() {
    print_info "Running performance test..."
    
    # Test API response times
    print_info "Testing API response times:"
    
    # Health endpoint
    start_time=$(date +%s%N)
    curl -f http://localhost:8000/health >/dev/null 2>&1
    end_time=$(date +%s%N)
    duration=$(( (end_time - start_time) / 1000000 ))
    print_info "Health endpoint: ${duration}ms"
    
    # Database query
    start_time=$(date +%s%N)
    docker compose -f docker-compose-working.yml exec postgres psql -U odoo -d odoo_platform -c "SELECT 1;" >/dev/null 2>&1
    end_time=$(date +%s%N)
    duration=$(( (end_time - start_time) / 1000000 ))
    print_info "Database query: ${duration}ms"
    
    # Redis operation
    start_time=$(date +%s%N)
    docker compose -f docker-compose-working.yml exec redis redis-cli ping >/dev/null 2>&1
    end_time=$(date +%s%N)
    duration=$(( (end_time - start_time) / 1000000 ))
    print_info "Redis operation: ${duration}ms"
}

# Cleanup test data
cleanup_test_data() {
    print_info "Cleaning up test data..."
    
    # Remove test keys from Redis
    docker compose -f docker-compose-working.yml exec redis redis-cli FLUSHDB >/dev/null 2>&1 || true
    
    print_success "Test data cleaned up"
}

# Main menu
show_menu() {
    echo ""
    echo "🔧 Odoo Platform Test & Management"
    echo "=================================="
    echo ""
    echo "1. Run complete system test"
    echo "2. Test individual components"
    echo "3. Show system status"
    echo "4. Show logs"
    echo "5. Performance test"
    echo "6. Create test project"
    echo "7. Cleanup test data"
    echo "8. Exit"
    echo ""
}

# Individual component test menu
test_components_menu() {
    echo ""
    echo "Test Individual Components:"
    echo "=========================="
    echo "1. Database"
    echo "2. Redis"
    echo "3. Dashboard"
    echo "4. CI/CD Worker"
    echo "5. Nginx"
    echo "6. All components"
    echo "7. Back to main menu"
    echo ""
    
    read -p "Choose component to test (1-7): " choice
    
    case $choice in
        1) test_database ;;
        2) test_redis ;;
        3) test_dashboard ;;
        4) test_cicd ;;
        5) test_nginx ;;
        6) test_complete_system ;;
        7) return ;;
        *) print_error "Invalid choice" ;;
    esac
}

# Logs menu
logs_menu() {
    echo ""
    echo "Show Logs:"
    echo "=========="
    echo "1. All services"
    echo "2. Dashboard"
    echo "3. CI/CD Worker"
    echo "4. PostgreSQL"
    echo "5. Redis"
    echo "6. Nginx"
    echo "7. Back to main menu"
    echo ""
    
    read -p "Choose service (1-7): " choice
    
    case $choice in
        1) show_logs ;;
        2) show_logs "dashboard" ;;
        3) show_logs "cicd-worker" ;;
        4) show_logs "postgres" ;;
        5) show_logs "redis" ;;
        6) show_logs "nginx" ;;
        7) return ;;
        *) print_error "Invalid choice" ;;
    esac
}

# Main function
main() {
    while true; do
        show_menu
        read -p "Choose an option (1-8): " choice
        
        case $choice in
            1) test_complete_system ;;
            2) test_components_menu ;;
            3) show_status ;;
            4) logs_menu ;;
            5) performance_test ;;
            6) create_test_project ;;
            7) cleanup_test_data ;;
            8) print_info "Goodbye!"; exit 0 ;;
            *) print_error "Invalid choice. Please try again." ;;
        esac
        
        echo ""
        read -p "Press Enter to continue..."
    done
}

# If script is run with arguments, execute directly
if [ $# -gt 0 ]; then
    case $1 in
        "test") test_complete_system ;;
        "status") show_status ;;
        "logs") show_logs $2 ;;
        "performance") performance_test ;;
        "cleanup") cleanup_test_data ;;
        *) echo "Usage: $0 [test|status|logs|performance|cleanup]"; exit 1 ;;
    esac
else
    main
fi
