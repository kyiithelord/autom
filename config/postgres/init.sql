-- Initialize Odoo Platform Database
-- This script sets up the main database and user management

-- Create main platform database
CREATE DATABASE odoo_platform;

-- Connect to the platform database
\c odoo_platform;

-- Create users table
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) DEFAULT 'user',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create projects table
CREATE TABLE projects (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description TEXT,
    repository_url VARCHAR(255) NOT NULL,
    owner_id INTEGER REFERENCES users(id),
    status VARCHAR(20) DEFAULT 'active',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create environments table
CREATE TABLE environments (
    id SERIAL PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    name VARCHAR(20) NOT NULL, -- dev, staging, production
    database_name VARCHAR(100) NOT NULL,
    container_name VARCHAR(100),
    port INTEGER,
    status VARCHAR(20) DEFAULT 'stopped',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, name)
);

-- Create builds table
CREATE TABLE builds (
    id SERIAL PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    branch VARCHAR(100) NOT NULL,
    commit_hash VARCHAR(40),
    commit_message TEXT,
    author_name VARCHAR(100),
    author_email VARCHAR(255),
    status VARCHAR(20) NOT NULL, -- building, success, failed
    image_tag VARCHAR(255),
    test_results JSONB,
    tests_total INTEGER,
    tests_passed INTEGER,
    tests_failed INTEGER,
    duration_seconds INTEGER,
    logs TEXT,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    completed_at TIMESTAMP,
    created_by INTEGER REFERENCES users(id)
);

-- Create deployments table
CREATE TABLE deployments (
    id SERIAL PRIMARY KEY,
    build_id INTEGER REFERENCES builds(id),
    environment_id INTEGER REFERENCES environments(id),
    status VARCHAR(20) NOT NULL, -- deploying, success, failed
    instance_url VARCHAR(255),
    deployed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deployed_by INTEGER REFERENCES users(id)
);

-- Create project members table
CREATE TABLE project_members (
    id SERIAL PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(20) DEFAULT 'member', -- owner, admin, member, viewer
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, user_id)
);

-- Create webhooks table
CREATE TABLE webhooks (
    id SERIAL PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    webhook_url VARCHAR(255) NOT NULL,
    secret VARCHAR(255),
    events TEXT[], -- push, pull_request, etc.
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Create backup table
CREATE TABLE backups (
    id SERIAL PRIMARY KEY,
    project_id INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    environment_id INTEGER REFERENCES environments(id),
    backup_type VARCHAR(20) NOT NULL, -- full, incremental
    file_path VARCHAR(255) NOT NULL,
    file_size BIGINT,
    status VARCHAR(20) DEFAULT 'created',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_by INTEGER REFERENCES users(id)
);

-- Create indexes for better performance
CREATE INDEX idx_projects_owner_id ON projects(owner_id);
CREATE INDEX idx_environments_project_id ON environments(project_id);
CREATE INDEX idx_builds_project_id ON builds(project_id);
CREATE INDEX idx_builds_status ON builds(status);
CREATE INDEX idx_deployments_build_id ON deployments(build_id);
CREATE INDEX idx_deployments_environment_id ON deployments(environment_id);
CREATE INDEX idx_project_members_project_id ON project_members(project_id);
CREATE INDEX idx_project_members_user_id ON project_members(user_id);
CREATE INDEX idx_webhooks_project_id ON webhooks(project_id);
CREATE INDEX idx_backups_project_id ON backups(project_id);

-- Create functions for database management
CREATE OR REPLACE FUNCTION create_project_database(project_name VARCHAR, environment_name VARCHAR)
RETURNS VARCHAR AS $$
DECLARE
    db_name VARCHAR;
BEGIN
    db_name := project_name || '_' || environment_name;
    
    -- Create database
    EXECUTE 'CREATE DATABASE ' || quote_ident(db_name);
    
    -- Create user for this database
    EXECUTE 'CREATE USER ' || quote_ident(db_name || '_user') || ' WITH PASSWORD ''secure_password''';
    
    -- Grant privileges
    EXECUTE 'GRANT ALL PRIVILEGES ON DATABASE ' || quote_ident(db_name) || ' TO ' || quote_ident(db_name || '_user');
    
    RETURN db_name;
END;
$$ LANGUAGE plpgsql;

-- Create function to drop project database
CREATE OR REPLACE FUNCTION drop_project_database(project_name VARCHAR, environment_name VARCHAR)
RETURNS BOOLEAN AS $$
DECLARE
    db_name VARCHAR;
    user_name VARCHAR;
BEGIN
    db_name := project_name || '_' || environment_name;
    user_name := db_name || '_user';
    
    -- Terminate connections to the database
    EXECUTE 'SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = ' || quote_literal(db_name);
    
    -- Drop database
    EXECUTE 'DROP DATABASE IF EXISTS ' || quote_ident(db_name);
    
    -- Drop user
    EXECUTE 'DROP USER IF EXISTS ' || quote_ident(user_name);
    
    RETURN true;
END;
$$ LANGUAGE plpgsql;

-- Create function to backup database
CREATE OR REPLACE FUNCTION backup_database(project_name VARCHAR, environment_name VARCHAR, backup_path VARCHAR)
RETURNS BOOLEAN AS $$
DECLARE
    db_name VARCHAR;
    backup_command VARCHAR;
BEGIN
    db_name := project_name || '_' || environment_name;
    backup_command := 'pg_dump -h localhost -U postgres -d ' || db_name || ' > ' || backup_path;
    
    -- Execute backup command (in real implementation, use proper pg_dump)
    PERFORM system(backup_command);
    
    RETURN true;
END;
$$ LANGUAGE plpgsql;

-- Insert default admin user
INSERT INTO users (username, email, password_hash, role) VALUES 
('admin', 'admin@odoo-platform.com', '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewdBPj4J/9.8.8.8', 'admin');

-- Create default project for testing
INSERT INTO projects (name, description, repository_url, owner_id) VALUES 
('demo-project', 'Demo Odoo Project', 'https://github.com/example/demo-odoo-project.git', 1);

-- Create default environments for demo project
INSERT INTO environments (project_id, name, database_name, status) VALUES 
(1, 'dev', 'demo-project_dev', 'stopped'),
(1, 'staging', 'demo-project_staging', 'stopped'),
(1, 'production', 'demo-project_production', 'stopped');

-- Grant permissions
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO odoo;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO odoo;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO odoo;
