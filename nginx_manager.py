#!/usr/bin/env python3
"""
Nginx Configuration Manager
Handles dynamic routing for Odoo projects
"""

import os
import logging
from typing import Dict, List, Optional
from jinja2 import Template

logger = logging.getLogger(__name__)

class NginxManager:
    def __init__(self, config_dir: str = "/home/akyii/Desktop/simple/config/nginx"):
        self.config_dir = config_dir
        self.projects_config = os.path.join(config_dir, "conf.d", "odoo-projects.conf")
        self.nginx_reload_cmd = ["docker", "exec", "nginx", "nginx", "-s", "reload"]
    
    def generate_project_config(self, project_id: str, domain: str, 
                              container_name: str, port: int) -> str:
        """Generate Nginx configuration for a project"""
        
        template = Template("""
# Configuration for {{ project_id }}
server {
    listen 443 ssl http2;
    server_name {{ domain }};
    
    ssl_certificate /etc/nginx/ssl/cert.pem;
    ssl_certificate_key /etc/nginx/ssl/key.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-RSA-AES128-GCM-SHA256:ECDHE-RSA-AES256-GCM-SHA384;
    ssl_prefer_server_ciphers off;
    
    # Security headers
    add_header X-Frame-Options SAMEORIGIN;
    add_header X-Content-Type-Options nosniff;
    add_header X-XSS-Protection "1; mode=block";
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    
    location / {
        proxy_pass http://{{ container_name }}:{{ port }};
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        # Odoo specific headers
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Port $server_port;
        
        # WebSocket support for Odoo
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        
        # Timeouts
        proxy_connect_timeout 60s;
        proxy_send_timeout 60s;
        proxy_read_timeout 60s;
        
        # Buffer settings
        proxy_buffering on;
        proxy_buffer_size 4k;
        proxy_buffers 8 4k;
    }
    
    # Static files
    location /web/static/ {
        proxy_pass http://{{ container_name }}:{{ port }};
        proxy_cache_valid 200 1d;
        proxy_cache_valid 404 1m;
        expires 1d;
        add_header Cache-Control "public, immutable";
    }
    
    # Long polling for Odoo
    location /longpolling {
        proxy_pass http://{{ container_name }}:{{ port }};
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
""")
        
        return template.render(
            project_id=project_id,
            domain=domain,
            container_name=container_name,
            port=port
        )
    
    def add_project_route(self, project_id: str, domain: str, 
                         container_name: str, port: int) -> bool:
        """Add routing configuration for a project"""
        try:
            # Generate configuration
            config = self.generate_project_config(project_id, domain, container_name, port)
            
            # Read existing configuration
            existing_config = ""
            if os.path.exists(self.projects_config):
                with open(self.projects_config, 'r') as f:
                    existing_config = f.read()
            
            # Check if project already exists
            if f"# Configuration for {project_id}" in existing_config:
                logger.warning(f"Configuration for {project_id} already exists")
                return False
            
            # Add new configuration
            new_config = existing_config + "\n" + config + "\n"
            
            # Write updated configuration
            with open(self.projects_config, 'w') as f:
                f.write(new_config)
            
            # Reload Nginx
            self.reload_nginx()
            
            logger.info(f"Added routing for {project_id} -> {domain}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to add project route: {e}")
            return False
    
    def remove_project_route(self, project_id: str) -> bool:
        """Remove routing configuration for a project"""
        try:
            if not os.path.exists(self.projects_config):
                return True
            
            # Read existing configuration
            with open(self.projects_config, 'r') as f:
                lines = f.readlines()
            
            # Find and remove project configuration
            new_lines = []
            skip_until_end = False
            
            for line in lines:
                if f"# Configuration for {project_id}" in line:
                    skip_until_end = True
                    continue
                elif skip_until_end and line.strip() == "}":
                    skip_until_end = False
                    continue
                elif not skip_until_end:
                    new_lines.append(line)
            
            # Write updated configuration
            with open(self.projects_config, 'w') as f:
                f.writelines(new_lines)
            
            # Reload Nginx
            self.reload_nginx()
            
            logger.info(f"Removed routing for {project_id}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to remove project route: {e}")
            return False
    
    def update_project_route(self, project_id: str, domain: str, 
                           container_name: str, port: int) -> bool:
        """Update routing configuration for a project"""
        # Remove existing configuration
        self.remove_project_route(project_id)
        
        # Add new configuration
        return self.add_project_route(project_id, domain, container_name, port)
    
    def list_project_routes(self) -> List[Dict[str, str]]:
        """List all configured project routes"""
        routes = []
        
        try:
            if not os.path.exists(self.projects_config):
                return routes
            
            with open(self.projects_config, 'r') as f:
                content = f.read()
            
            # Parse configuration to extract project information
            # This is a simplified parser - in production, use a proper nginx config parser
            lines = content.split('\n')
            current_project = None
            
            for line in lines:
                line = line.strip()
                if line.startswith('# Configuration for '):
                    current_project = line.replace('# Configuration for ', '')
                elif line.startswith('server_name ') and current_project:
                    domain = line.replace('server_name ', '').replace(';', '')
                    routes.append({
                        'project_id': current_project,
                        'domain': domain
                    })
                    current_project = None
            
        except Exception as e:
            logger.error(f"Failed to list project routes: {e}")
        
        return routes
    
    def reload_nginx(self) -> bool:
        """Reload Nginx configuration"""
        try:
            import subprocess
            result = subprocess.run(self.nginx_reload_cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                logger.info("Nginx configuration reloaded successfully")
                return True
            else:
                logger.error(f"Failed to reload Nginx: {result.stderr}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to reload Nginx: {e}")
            return False
    
    def test_configuration(self) -> bool:
        """Test Nginx configuration"""
        try:
            import subprocess
            test_cmd = ["docker", "exec", "nginx", "nginx", "-t"]
            result = subprocess.run(test_cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                logger.info("Nginx configuration test passed")
                return True
            else:
                logger.error(f"Nginx configuration test failed: {result.stderr}")
                return False
                
        except Exception as e:
            logger.error(f"Failed to test Nginx configuration: {e}")
            return False

# Example usage
if __name__ == "__main__":
    nginx_manager = NginxManager()
    
    # Add a project route
    nginx_manager.add_project_route(
        project_id="demo-project",
        domain="demo.localhost",
        container_name="odoo-demo-project-staging",
        port=8069
    )
    
    # List routes
    routes = nginx_manager.list_project_routes()
    print("Configured routes:", routes)
