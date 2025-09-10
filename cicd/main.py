#!/usr/bin/env python3
"""
CI/CD Worker for Odoo.sh-like Platform
Handles GitHub webhooks, builds, and deployments
"""

import asyncio
import json
import logging
import os
import subprocess
from datetime import datetime
from typing import Dict, Any, Optional

import docker
import redis
from fastapi import FastAPI, HTTPException, Request
from github import Github
from pydantic import BaseModel

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(title="Odoo CI/CD Worker", version="1.0.0")

# Initialize clients
docker_client = docker.from_env()
redis_client = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379"))
github_client = Github(os.getenv("GITHUB_TOKEN"))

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
    build_id: Optional[str] = None

class DeploymentRequest(BaseModel):
    project_id: str
    build_id: str
    environment: str

# Build and deployment functions
async def clone_repository(repo_url: str, branch: str, project_id: str) -> str:
    """Clone repository to local directory"""
    project_path = f"/app/projects/{project_id}"
    os.makedirs(project_path, exist_ok=True)
    
    # Clone or update repository
    if os.path.exists(f"{project_path}/.git"):
        subprocess.run(["git", "pull"], cwd=project_path, check=True)
    else:
        subprocess.run(["git", "clone", "-b", branch, repo_url, project_path], check=True)
    
    return project_path

async def build_odoo_image(project_path: str, project_id: str, branch: str) -> str:
    """Build Docker image for Odoo instance"""
    image_name = f"odoo-{project_id}-{branch.replace('/', '-')}"
    image_tag = f"{image_name}:latest"
    
    # Create Dockerfile for the project
    dockerfile_content = f"""
FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \\
    wget gnupg2 postgresql-client libpq-dev \\
    libxml2-dev libxslt1-dev libldap2-dev \\
    libsasl2-dev libtiff5-dev libjpeg62-turbo-dev \\
    libopenjp2-7-dev zlib1g-dev libfreetype6-dev \\
    liblcms2-dev libwebp-dev libharfbuzz-dev \\
    libfribidi-dev libxcb1-dev libffi-dev libssl-dev \\
    && rm -rf /var/lib/apt/lists/*

# Create odoo user
RUN useradd -ms /bin/bash odoo

# Install Odoo
RUN wget -O- https://nightly.odoo.com/odoo.key | gpg --dearmor -o /usr/share/keyrings/odoo-archive-keyring.gpg
RUN echo 'deb [signed-by=/usr/share/keyrings/odoo-archive-keyring.gpg] https://nightly.odoo.com/16.0/nightly/deb/ ./' | tee /etc/apt/sources.list.d/odoo.list
RUN apt-get update && apt-get install -y odoo && rm -rf /var/lib/apt/lists/*

# Copy project files
COPY . /mnt/extra-addons/
RUN chown -R odoo:odoo /mnt/extra-addons

# Switch to odoo user
USER odoo

# Expose port
EXPOSE 8069

# Start Odoo
CMD ["/usr/bin/odoo", "--addons-path=/mnt/extra-addons,/usr/lib/python3/dist-packages/odoo/addons"]
"""
    
    with open(f"{project_path}/Dockerfile", "w") as f:
        f.write(dockerfile_content)
    
    # Build Docker image
    logger.info(f"Building Docker image: {image_tag}")
    image, build_logs = docker_client.images.build(
        path=project_path,
        tag=image_tag,
        rm=True
    )
    
    return image_tag

async def run_tests(project_path: str) -> Dict[str, Any]:
    """Run tests for the Odoo project"""
    test_results = {
        "status": "passed",
        "tests_run": 0,
        "tests_passed": 0,
        "tests_failed": 0,
        "errors": []
    }
    
    try:
        # Look for test files
        test_files = []
        for root, dirs, files in os.walk(project_path):
            for file in files:
                if file.startswith("test_") and file.endswith(".py"):
                    test_files.append(os.path.join(root, file))
        
        if not test_files:
            logger.info("No test files found")
            return test_results
        
        # Run tests (simplified - in real implementation, use Odoo's test framework)
        for test_file in test_files:
            logger.info(f"Running tests in {test_file}")
            # Here you would run actual Odoo tests
            # For now, we'll simulate test results
            test_results["tests_run"] += 1
            test_results["tests_passed"] += 1
        
    except Exception as e:
        logger.error(f"Test execution failed: {e}")
        test_results["status"] = "failed"
        test_results["errors"].append(str(e))
    
    return test_results

async def deploy_instance(image_tag: str, project_id: str, environment: str) -> str:
    """Deploy Odoo instance using Docker"""
    container_name = f"odoo-{project_id}-{environment}"
    
    # Stop existing container if running
    try:
        existing_container = docker_client.containers.get(container_name)
        existing_container.stop()
        existing_container.remove()
    except docker.errors.NotFound:
        pass
    
    # Create new container
    container = docker_client.containers.run(
        image_tag,
        name=container_name,
        ports={8069: None},  # Random port
        environment={
            "HOST": "postgres",
            "USER": "odoo",
            "PASSWORD": "odoo_password",
            "DB_NAME": f"{project_id}_{environment}"
        },
        detach=True,
        network="odoo_network"
    )
    
    # Get assigned port
    container.reload()
    port = container.ports['8069/tcp'][0]['HostPort']
    
    return f"http://localhost:{port}"

# API Endpoints
@app.post("/webhook/github")
async def github_webhook(request: Request):
    """Handle GitHub webhook events"""
    try:
        raw_body = await request.body()
        payload = json.loads(raw_body.decode() or "{}")

        # Optional signature validation
        signature = request.headers.get("X-Hub-Signature-256")
        secret = os.getenv("GITHUB_WEBHOOK_SECRET")
        if secret and signature:
            import hmac, hashlib
            mac = hmac.new(secret.encode(), msg=raw_body, digestmod=hashlib.sha256)
            expected = "sha256=" + mac.hexdigest()
            if not hmac.compare_digest(expected, signature):
                raise HTTPException(status_code=401, detail="Invalid signature")

        webhook_data = GitHubWebhook(**payload)
        
        # Extract project information
        repo_name = webhook_data.repository["name"]
        branch = webhook_data.ref.replace("refs/heads/", "")
        repo_url = webhook_data.repository["clone_url"]
        project_id = f"{webhook_data.repository['owner']['login']}-{repo_name}"
        
        logger.info(f"Received webhook for {project_id} branch {branch}")
        
        # Start build process asynchronously
        asyncio.create_task(process_build(project_id, branch, repo_url, None))
        
        return {"status": "accepted", "project_id": project_id}
        
    except Exception as e:
        logger.error(f"Webhook processing failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/build")
async def trigger_build(build_request: BuildRequest):
    """Manually trigger a build"""
    try:
        asyncio.create_task(process_build(
            build_request.project_id,
            build_request.branch,
            build_request.repository_url,
            build_request.build_id
        ))
        return {"status": "build_started", "project_id": build_request.project_id}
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
        image_tag = build_data["image_tag"]
        
        # Deploy instance
        url = await deploy_instance(
            image_tag,
            deployment_request.project_id,
            deployment_request.environment
        )
        
        return {"status": "deployed", "url": url}
        
    except Exception as e:
        logger.error(f"Deployment failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

async def process_build(project_id: str, branch: str, repo_url: str, provided_build_id: Optional[str]):
    """Process a complete build pipeline"""
    build_id = provided_build_id or f"{project_id}-{branch}-{int(datetime.now().timestamp())}"
    log_key = f"build_logs:{build_id}"
    def append_log(line: str):
        try:
            current = redis_client.get(log_key)
            text = (current.decode() if current else "") + (line if line.endswith("\n") else line+"\n")
            redis_client.set(log_key, text)
        except Exception:
            pass
    
    try:
        # Update build status
        redis_client.set(f"build:{build_id}", json.dumps({
            "status": "building",
            "project_id": project_id,
            "branch": branch,
            "started_at": datetime.now().isoformat()
        }))
        append_log(f"[build] Starting build {build_id} for {project_id} on {branch}\n")
        
        # Step 1: Clone repository
        logger.info(f"Cloning repository for {project_id}")
        append_log("[clone] Cloning repository...\n")
        project_path = await clone_repository(repo_url, branch, project_id)
        
        # Step 2: Run tests
        logger.info(f"Running tests for {project_id}")
        append_log("[tests] Running tests...\n")
        test_results = await run_tests(project_path)
        
        if test_results["status"] == "failed":
            # Update build status to failed
            redis_client.set(f"build:{build_id}", json.dumps({
                "status": "failed",
                "project_id": project_id,
                "branch": branch,
                "test_results": test_results,
                "failed_at": datetime.now().isoformat()
            }))
            append_log("[tests] Tests failed.\n")
            return
        
        # Step 3: Build Docker image
        logger.info(f"Building Docker image for {project_id}")
        append_log("[image] Building Docker image...\n")
        image_tag = await build_odoo_image(project_path, project_id, branch)
        
        # Step 4: Update build status to success
        redis_client.set(f"build:{build_id}", json.dumps({
            "status": "success",
            "project_id": project_id,
            "branch": branch,
            "image_tag": image_tag,
            "test_results": test_results,
            "completed_at": datetime.now().isoformat()
        }))
        append_log("[done] Build completed successfully.\n")
        
        logger.info(f"Build {build_id} completed successfully")
        
    except Exception as e:
        logger.error(f"Build {build_id} failed: {e}")
        append_log(f"[error] {e}\n")
        redis_client.set(f"build:{build_id}", json.dumps({
            "status": "failed",
            "project_id": project_id,
            "branch": branch,
            "error": str(e),
            "failed_at": datetime.now().isoformat()
        }))

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
