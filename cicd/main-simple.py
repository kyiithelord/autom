#!/usr/bin/env python3
"""
Simplified CI/CD Worker for Odoo Platform
Basic version without Docker integration for testing
"""

import asyncio
import json
import logging
import os
from datetime import datetime
from typing import Dict, Any

import redis
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(title="Odoo CI/CD Worker (Simple)", version="1.0.0")

# Initialize Redis client
redis_client = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://redis:6379"))

# Models
class GitHubWebhook(BaseModel):
    ref: str
    repository: Dict[str, Any]
    commits: list
    pusher: Dict[str, Any]

class BuildRequest(BaseModel):
    project_id: str
    branch: str
    repository_url: str
    environment: str = "staging"

class DeploymentRequest(BaseModel):
    project_id: str
    build_id: str
    environment: str

# API Endpoints
@app.post("/webhook/github")
async def github_webhook(request: Request):
    """Handle GitHub webhook events"""
    try:
        payload = await request.json()
        webhook_data = GitHubWebhook(**payload)
        
        # Extract project information
        repo_name = webhook_data.repository["name"]
        branch = webhook_data.ref.replace("refs/heads/", "")
        repo_url = webhook_data.repository["clone_url"]
        project_id = f"{webhook_data.repository['owner']['login']}-{repo_name}"
        
        logger.info(f"Received webhook for {project_id} branch {branch}")
        
        # Store webhook data in Redis
        webhook_key = f"webhook:{project_id}:{int(datetime.now().timestamp())}"
        redis_client.set(webhook_key, json.dumps(payload))
        
        return {"status": "received", "project_id": project_id}
        
    except Exception as e:
        logger.error(f"Webhook processing failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/build")
async def trigger_build(build_request: BuildRequest):
    """Manually trigger a build"""
    try:
        build_id = f"{build_request.project_id}-{build_request.branch}-{int(datetime.now().timestamp())}"
        
        # Store build request
        build_data = {
            "build_id": build_id,
            "project_id": build_request.project_id,
            "branch": build_request.branch,
            "repository_url": build_request.repository_url,
            "environment": build_request.environment,
            "status": "queued",
            "created_at": datetime.now().isoformat()
        }
        
        redis_client.set(f"build:{build_id}", json.dumps(build_data))
        
        logger.info(f"Build {build_id} queued")
        return {"status": "build_queued", "build_id": build_id}
        
    except Exception as e:
        logger.error(f"Build trigger failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/deploy")
async def deploy(deployment_request: DeploymentRequest):
    """Deploy a specific build"""
    try:
        # Get build information from Redis
        build_info = redis_client.get(f"build:{deployment_request.build_id}")
        if not build_info:
            raise HTTPException(status_code=404, detail="Build not found")
        
        build_data = json.loads(build_info)
        
        # Create deployment record
        deployment_data = {
            "deployment_id": f"deploy-{deployment_request.build_id}",
            "build_id": deployment_request.build_id,
            "project_id": build_data["project_id"],
            "environment": deployment_request.environment,
            "status": "deployed",
            "deployed_at": datetime.now().isoformat()
        }
        
        redis_client.set(f"deployment:{deployment_data['deployment_id']}", json.dumps(deployment_data))
        
        logger.info(f"Deployment {deployment_data['deployment_id']} completed")
        return {"status": "deployed", "deployment_id": deployment_data["deployment_id"]}
        
    except Exception as e:
        logger.error(f"Deployment failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/builds")
async def list_builds():
    """List all builds"""
    try:
        build_keys = redis_client.keys("build:*")
        builds = []
        
        for key in build_keys:
            build_data = redis_client.get(key)
            if build_data:
                builds.append(json.loads(build_data))
        
        return {"builds": builds}
        
    except Exception as e:
        logger.error(f"Failed to list builds: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/deployments")
async def list_deployments():
    """List all deployments"""
    try:
        deployment_keys = redis_client.keys("deployment:*")
        deployments = []
        
        for key in deployment_keys:
            deployment_data = redis_client.get(key)
            if deployment_data:
                deployments.append(json.loads(deployment_data))
        
        return {"deployments": deployments}
        
    except Exception as e:
        logger.error(f"Failed to list deployments: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    try:
        # Test Redis connection
        redis_client.ping()
        return {"status": "healthy", "timestamp": datetime.now().isoformat()}
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return {"status": "unhealthy", "error": str(e)}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
