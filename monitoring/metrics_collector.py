#!/usr/bin/env python3
"""
Metrics Collector for Odoo Platform
Collects metrics from various services and exposes them for Prometheus
"""

import asyncio
import logging
import time
from datetime import datetime
from typing import Dict, List, Optional

import asyncpg
import redis
from prometheus_client import Counter, Gauge, Histogram, start_http_server, CollectorRegistry

logger = logging.getLogger(__name__)

class MetricsCollector:
    def __init__(self, database_url: str, redis_url: str):
        self.database_url = database_url
        self.redis_url = redis_url
        self.redis_client = redis.Redis.from_url(redis_url)
        
        # Create custom registry
        self.registry = CollectorRegistry()
        
        # Define metrics
        self.build_counter = Counter(
            'odoo_builds_total',
            'Total number of builds',
            ['status', 'project_id'],
            registry=self.registry
        )
        
        self.deployment_counter = Counter(
            'odoo_deployments_total',
            'Total number of deployments',
            ['status', 'environment', 'project_id'],
            registry=self.registry
        )
        
        self.active_instances = Gauge(
            'odoo_active_instances',
            'Number of active Odoo instances',
            ['environment'],
            registry=self.registry
        )
        
        self.build_duration = Histogram(
            'odoo_build_duration_seconds',
            'Build duration in seconds',
            ['project_id'],
            registry=self.registry
        )
        
        self.deployment_duration = Histogram(
            'odoo_deployment_duration_seconds',
            'Deployment duration in seconds',
            ['environment', 'project_id'],
            registry=self.registry
        )
        
        self.database_connections = Gauge(
            'odoo_database_connections',
            'Number of database connections',
            ['database_name'],
            registry=self.registry
        )
        
        self.project_count = Gauge(
            'odoo_projects_total',
            'Total number of projects',
            registry=self.registry
        )
        
        self.user_count = Gauge(
            'odoo_users_total',
            'Total number of users',
            registry=self.registry
        )
        
        self.redis_memory_usage = Gauge(
            'odoo_redis_memory_bytes',
            'Redis memory usage in bytes',
            registry=self.registry
        )
        
        self.redis_connected_clients = Gauge(
            'odoo_redis_connected_clients',
            'Number of connected Redis clients',
            registry=self.registry
        )
    
    async def collect_metrics(self):
        """Collect metrics from all sources"""
        try:
            # Collect database metrics
            await self.collect_database_metrics()
            
            # Collect Redis metrics
            await self.collect_redis_metrics()
            
            # Collect build metrics
            await self.collect_build_metrics()
            
            # Collect deployment metrics
            await self.collect_deployment_metrics()
            
            logger.info("Metrics collected successfully")
            
        except Exception as e:
            logger.error(f"Error collecting metrics: {e}")
    
    async def collect_database_metrics(self):
        """Collect database-related metrics"""
        try:
            conn = await asyncpg.connect(self.database_url)
            
            # Count projects
            project_count = await conn.fetchval("SELECT COUNT(*) FROM projects")
            self.project_count.set(project_count)
            
            # Count users
            user_count = await conn.fetchval("SELECT COUNT(*) FROM users")
            self.user_count.set(user_count)
            
            # Count database connections per project
            databases = await conn.fetch("""
                SELECT database_name, COUNT(*) as connection_count
                FROM environments 
                WHERE status = 'running'
                GROUP BY database_name
            """)
            
            for db in databases:
                self.database_connections.labels(
                    database_name=db['database_name']
                ).set(db['connection_count'])
            
            await conn.close()
            
        except Exception as e:
            logger.error(f"Error collecting database metrics: {e}")
    
    async def collect_redis_metrics(self):
        """Collect Redis-related metrics"""
        try:
            # Get Redis info
            info = self.redis_client.info()
            
            # Memory usage
            memory_usage = info.get('used_memory', 0)
            self.redis_memory_usage.set(memory_usage)
            
            # Connected clients
            connected_clients = info.get('connected_clients', 0)
            self.redis_connected_clients.set(connected_clients)
            
        except Exception as e:
            logger.error(f"Error collecting Redis metrics: {e}")
    
    async def collect_build_metrics(self):
        """Collect build-related metrics"""
        try:
            conn = await asyncpg.connect(self.database_url)
            
            # Get build statistics
            builds = await conn.fetch("""
                SELECT project_id, status, COUNT(*) as count
                FROM builds
                WHERE started_at > NOW() - INTERVAL '24 hours'
                GROUP BY project_id, status
            """)
            
            for build in builds:
                self.build_counter.labels(
                    status=build['status'],
                    project_id=str(build['project_id'])
                ).inc(build['count'])
            
            # Get build durations
            build_durations = await conn.fetch("""
                SELECT project_id, 
                       EXTRACT(EPOCH FROM (completed_at - started_at)) as duration
                FROM builds
                WHERE status = 'success' 
                AND completed_at IS NOT NULL
                AND started_at > NOW() - INTERVAL '24 hours'
            """)
            
            for build in build_durations:
                if build['duration']:
                    self.build_duration.labels(
                        project_id=str(build['project_id'])
                    ).observe(build['duration'])
            
            await conn.close()
            
        except Exception as e:
            logger.error(f"Error collecting build metrics: {e}")
    
    async def collect_deployment_metrics(self):
        """Collect deployment-related metrics"""
        try:
            conn = await asyncpg.connect(self.database_url)
            
            # Get deployment statistics
            deployments = await conn.fetch("""
                SELECT p.id as project_id, e.name as environment, d.status, COUNT(*) as count
                FROM deployments d
                JOIN environments e ON d.environment_id = e.id
                JOIN projects p ON e.project_id = p.id
                WHERE d.deployed_at > NOW() - INTERVAL '24 hours'
                GROUP BY p.id, e.name, d.status
            """)
            
            for deployment in deployments:
                self.deployment_counter.labels(
                    status=deployment['status'],
                    environment=deployment['environment'],
                    project_id=str(deployment['project_id'])
                ).inc(deployment['count'])
            
            # Count active instances by environment
            active_instances = await conn.fetch("""
                SELECT e.name as environment, COUNT(*) as count
                FROM environments e
                WHERE e.status = 'running'
                GROUP BY e.name
            """)
            
            for instance in active_instances:
                self.active_instances.labels(
                    environment=instance['environment']
                ).set(instance['count'])
            
            await conn.close()
            
        except Exception as e:
            logger.error(f"Error collecting deployment metrics: {e}")
    
    def start_metrics_server(self, port: int = 8001):
        """Start Prometheus metrics server"""
        start_http_server(port, registry=self.registry)
        logger.info(f"Metrics server started on port {port}")

async def main():
    """Main function to run metrics collector"""
    # Configuration
    DATABASE_URL = "postgresql://odoo:odoo_password@postgres:5432/odoo_platform"
    REDIS_URL = "redis://redis:6379"
    
    # Create metrics collector
    collector = MetricsCollector(DATABASE_URL, REDIS_URL)
    
    # Start metrics server
    collector.start_metrics_server(8001)
    
    # Collect metrics every 30 seconds
    while True:
        await collector.collect_metrics()
        await asyncio.sleep(30)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
