#!/usr/bin/env python3
"""
Odoo Platform Management Dashboard
FastAPI-based web application for managing Odoo projects
"""

import asyncio
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Dict, List, Optional

import asyncpg
import redis
from fastapi import FastAPI, HTTPException, Depends, status
from fastapi import Header
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.requests import Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.websockets import WebSocket
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastAPI app
app = FastAPI(
    title="Odoo Platform Dashboard",
    description="Management dashboard for Odoo.sh-like platform",
    version="1.0.0"
)

# Security
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()

# Configuration
SECRET_KEY = os.getenv("JWT_SECRET_KEY", "your-secret-key-here")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# GitHub OAuth
GITHUB_CLIENT_ID = os.getenv("GITHUB_CLIENT_ID")
GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET")
GITHUB_OAUTH_REDIRECT = os.getenv("GITHUB_OAUTH_REDIRECT", "http://localhost:8000/api/auth/github/callback")

# Database and Redis connections
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://odoo:odoo_password@postgres:5432/odoo_platform")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379")

# Initialize clients
redis_client = redis.Redis.from_url(REDIS_URL)

# Templates
templates = Jinja2Templates(directory="templates")

# Mount static files
app.mount("/static", StaticFiles(directory="static"), name="static")

# Pydantic models
class UserCreate(BaseModel):
    username: str
    email: str
    password: str

class UserLogin(BaseModel):
    username: str
    password: str

class ProjectCreate(BaseModel):
    name: str
    description: str
    repository_url: str

class ProjectAutoCreate(BaseModel):
    name: str
    description: Optional[str] = None
    private: bool = True

class ProjectUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    repository_url: Optional[str] = None

class BuildRequest(BaseModel):
    branch: str
    environment: str = "staging"
    commit_hash: Optional[str] = None
    commit_message: Optional[str] = None
    author_name: Optional[str] = None
    author_email: Optional[str] = None

class DeploymentRequest(BaseModel):
    build_id: int
    environment: str

class Token(BaseModel):
    access_token: str
    token_type: str

class GitHubWebhook(BaseModel):
    ref: Optional[str] = None
    after: Optional[str] = None
    head_commit: Optional[dict] = None
    repository: Optional[dict] = None
    pusher: Optional[dict] = None

class BranchCreate(BaseModel):
    name: str

class SnapshotRequest(BaseModel):
    environment: str
    note: Optional[str] = None

class RestoreRequest(BaseModel):
    environment: str
    backup_id: Optional[int] = None

# Database functions
async def get_db_connection():
    """Get database connection"""
    return await asyncpg.connect(DATABASE_URL)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password"""
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    """Hash password"""
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Create JWT access token"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Get current authenticated user"""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    conn = await get_db_connection()
    try:
        user = await conn.fetchrow("SELECT * FROM users WHERE username = $1", username)
        if user is None:
            raise credentials_exception
        return dict(user)
    finally:
        await conn.close()

# --- Startup migration helpers ---
async def ensure_github_columns():
    """Ensure users table has columns to store GitHub identity and token."""
    conn = await get_db_connection()
    try:
        # Check columns
        cols = await conn.fetch("""
            SELECT column_name FROM information_schema.columns
            WHERE table_name='users' AND column_name IN ('github_username','github_token')
        """)
        have = {c['column_name'] for c in cols}
        if 'github_username' not in have:
            await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS github_username VARCHAR(255)")
        if 'github_token' not in have:
            await conn.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS github_token TEXT")
    finally:
        await conn.close()

@app.on_event("startup")
async def on_startup():
    try:
        await ensure_github_columns()
    except Exception:
        logger.exception("Startup migration failed")

# API Routes
@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """Main dashboard page (History)"""
    return templates.TemplateResponse("pages/history.html", {"request": request, "current_tab": "history"})

@app.get("/projects", response_class=HTMLResponse)
async def page_projects(request: Request):
    return templates.TemplateResponse("pages/projects.html", {"request": request, "current_tab": "projects"})

@app.get("/branches", response_class=HTMLResponse)
async def page_branches(request: Request):
    return templates.TemplateResponse("pages/branches.html", {"request": request, "current_tab": "branches"})

@app.get("/builds", response_class=HTMLResponse)
async def page_builds(request: Request):
    return templates.TemplateResponse("pages/builds.html", {"request": request, "current_tab": "builds"})

@app.get("/deployments", response_class=HTMLResponse)
async def page_deployments(request: Request):
    return templates.TemplateResponse("pages/deployments.html", {"request": request, "current_tab": "deployments"})

@app.get("/logs", response_class=HTMLResponse)
async def page_logs(request: Request):
    return templates.TemplateResponse("pages/logs.html", {"request": request, "current_tab": "logs"})

@app.get("/settings", response_class=HTMLResponse)
async def page_settings(request: Request):
    return templates.TemplateResponse("pages/settings.html", {"request": request, "current_tab": "settings"})

# Additional top tab pages
@app.get("/mails", response_class=HTMLResponse)
async def page_mails(request: Request):
    return templates.TemplateResponse("mails.html", {"request": request, "current_tab": "mails"})

@app.get("/shell", response_class=HTMLResponse)
async def page_shell(request: Request):
    return templates.TemplateResponse("shell.html", {"request": request, "current_tab": "shell"})

@app.get("/editor", response_class=HTMLResponse)
async def page_editor(request: Request):
    return templates.TemplateResponse("editor.html", {"request": request, "current_tab": "editor"})

@app.get("/monitor", response_class=HTMLResponse)
async def page_monitor(request: Request):
    return templates.TemplateResponse("monitor.html", {"request": request, "current_tab": "monitor"})

@app.get("/api/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    """Return current authenticated user basic profile."""
    return {
        "id": current_user.get("id"),
        "username": current_user.get("username"),
        "email": current_user.get("email"),
        "role": current_user.get("role")
    }

@app.get("/api/projects/{project_id}/branches")
async def get_branches(project_id: int, current_user: dict = Depends(get_current_user)):
    """Return branches grouped by environments (Production/Staging/Development).
    For now we map environments table names dev/staging/production to groups and synthesize health/version.
    """
    conn = await get_db_connection()
    try:
        # Access control
        proj = await conn.fetchrow(
            """
            SELECT id FROM projects WHERE id = $1 AND (owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm WHERE pm.project_id = $1 AND pm.user_id = $2
            ))
            """,
            project_id, current_user["id"]
        )
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found")

        envs = await conn.fetch(
            """SELECT name, status FROM environments WHERE project_id = $1""",
            project_id
        )
        def to_branch(env):
            name = env["name"]
            return {
                "name": name,
                "healthy": env["status"] in ("running", "started", "success"),
                "odoo_version": "18.0",
                "active": name in ("dev", "main")
            }
        groups = {"production": [], "staging": [], "development": []}
        for e in envs:
            if e["name"] == "production":
                groups["production"].append(to_branch(e))
            elif e["name"] == "staging":
                groups["staging"].append(to_branch(e))
            else:
                groups["development"].append(to_branch(e))
        return groups
    finally:
        await conn.close()

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Login page"""
    return templates.TemplateResponse("login.html", {"request": request})

@app.post("/api/auth/register", response_model=Token)
async def register(user: UserCreate):
    """Register new user"""
    conn = await get_db_connection()
    try:
        # Check if user already exists
        existing_user = await conn.fetchrow(
            "SELECT id FROM users WHERE username = $1 OR email = $2",
            user.username, user.email
        )
        if existing_user:
            raise HTTPException(
                status_code=400,
                detail="Username or email already registered"
            )
        
        # Create user
        hashed_password = get_password_hash(user.password)
        user_id = await conn.fetchval(
            "INSERT INTO users (username, email, password_hash) VALUES ($1, $2, $3) RETURNING id",
            user.username, user.email, hashed_password
        )
        
        # Create access token
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": user.username}, expires_delta=access_token_expires
        )
        
        return {"access_token": access_token, "token_type": "bearer"}
        
    finally:
        await conn.close()

@app.post("/api/auth/login", response_model=Token)
async def login(user: UserLogin):
    """Login user"""
    conn = await get_db_connection()
    try:
        # Get user from database
        db_user = await conn.fetchrow(
            "SELECT * FROM users WHERE username = $1", user.username
        )
        if not db_user or not verify_password(user.password, db_user["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect username or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        
        # Create access token
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(
            data={"sub": user.username}, expires_delta=access_token_expires
        )
        
        return {"access_token": access_token, "token_type": "bearer"}
        
    finally:
        await conn.close()

# --- GitHub OAuth ---
@app.get("/api/auth/github/login")
async def github_login():
    if not GITHUB_CLIENT_ID:
        raise HTTPException(status_code=500, detail="GitHub OAuth is not configured")
    import urllib.parse
    params = {
        "client_id": GITHUB_CLIENT_ID,
        "redirect_uri": GITHUB_OAUTH_REDIRECT,
        "scope": "repo user",
    }
    url = "https://github.com/login/oauth/authorize?" + urllib.parse.urlencode(params)
    return JSONResponse({"redirect": url})

@app.get("/api/auth/github/callback")
async def github_callback(code: Optional[str] = None):
    if not (GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET):
        raise HTTPException(status_code=500, detail="GitHub OAuth is not configured")
    if not code:
        raise HTTPException(status_code=400, detail="Missing code")

    import httpx
    # Exchange code for token
    async with httpx.AsyncClient() as client:
        token_resp = await client.post(
            "https://github.com/login/oauth/access_token",
            headers={"Accept": "application/json"},
            data={
                "client_id": GITHUB_CLIENT_ID,
                "client_secret": GITHUB_CLIENT_SECRET,
                "code": code,
                "redirect_uri": GITHUB_OAUTH_REDIRECT,
            },
        )
        if token_resp.status_code != 200:
            raise HTTPException(status_code=500, detail="GitHub token exchange failed")
        token_json = token_resp.json()
        gh_token = token_json.get("access_token")
        if not gh_token:
            raise HTTPException(status_code=500, detail="GitHub access_token missing")

        # Fetch user info
        user_resp = await client.get(
            "https://api.github.com/user",
            headers={"Authorization": f"token {gh_token}", "Accept": "application/vnd.github+json"},
        )
        if user_resp.status_code != 200:
            raise HTTPException(status_code=500, detail="Failed to fetch GitHub user")
        gh_user = user_resp.json()
        gh_login = gh_user.get("login")
        gh_email = gh_user.get("email") or f"{gh_login}@users.noreply.github.com"

    # Upsert local user and store token
    conn = await get_db_connection()
    try:
        existing = await conn.fetchrow("SELECT * FROM users WHERE github_username=$1 OR username=$1", gh_login)
        if existing:
            await conn.execute(
                "UPDATE users SET github_username=$1, github_token=$2, updated_at=NOW() WHERE id=$3",
                gh_login, gh_token, existing["id"],
            )
            user_row = await conn.fetchrow("SELECT * FROM users WHERE id=$1", existing["id"])
        else:
            # Create with random password hash
            hashed = get_password_hash(os.urandom(16).hex())
            user_id = await conn.fetchval(
                "INSERT INTO users (username, email, password_hash, role, github_username, github_token) VALUES ($1,$2,$3,'user',$4,$5) RETURNING id",
                gh_login, gh_email, hashed, gh_login, gh_token,
            )
            user_row = await conn.fetchrow("SELECT * FROM users WHERE id=$1", user_id)

        # Issue JWT
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        access_token = create_access_token(data={"sub": user_row["username"]}, expires_delta=access_token_expires)
        # Minimal HTML to store token and redirect to root
        html = f"""
        <script>
          localStorage.setItem('authToken', '{access_token}');
          window.location = '/';
        </script>
        """
        return HTMLResponse(content=html)
    finally:
        await conn.close()

@app.get("/api/projects")
async def get_projects(current_user: dict = Depends(get_current_user)):
    """Get all projects for current user"""
    conn = await get_db_connection()
    try:
        # Get projects where user is owner or member
        projects = await conn.fetch("""
            SELECT p.*, 
                   COUNT(DISTINCT e.id) as environment_count,
                   COUNT(DISTINCT b.id) as build_count
            FROM projects p
            LEFT JOIN environments e ON p.id = e.project_id
            LEFT JOIN builds b ON p.id = b.project_id
            WHERE p.owner_id = $1 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = p.id AND pm.user_id = $1
            )
            GROUP BY p.id
            ORDER BY p.created_at DESC
        """, current_user["id"])
        
        return [dict(project) for project in projects]
        
    finally:
        await conn.close()

@app.post("/api/projects")
async def create_project(project: ProjectCreate, current_user: dict = Depends(get_current_user)):
    """Create new project"""
    conn = await get_db_connection()
    try:
        # Create project
        project_id = await conn.fetchval("""
            INSERT INTO projects (name, description, repository_url, owner_id)
            VALUES ($1, $2, $3, $4) RETURNING id
        """, project.name, project.description, project.repository_url, current_user["id"])
        
        # Create default environments
        environments = ["dev", "staging", "production"]
        for env in environments:
            await conn.execute("""
                INSERT INTO environments (project_id, name, database_name, status)
                VALUES ($1, $2, $3, 'stopped')
            """, project_id, env, f"{project.name}_{env}")
        
        return {"id": project_id, "message": "Project created successfully"}
        
    finally:
        await conn.close()

@app.get("/api/projects/{project_id}")
async def get_project(project_id: int, current_user: dict = Depends(get_current_user)):
    """Get project details"""
    conn = await get_db_connection()
    try:
        # Get project
        project = await conn.fetchrow("""
            SELECT p.*, 
                   COUNT(DISTINCT e.id) as environment_count,
                   COUNT(DISTINCT b.id) as build_count
            FROM projects p
            LEFT JOIN environments e ON p.id = e.project_id
            LEFT JOIN builds b ON p.id = b.project_id
            WHERE p.id = $1 AND (p.owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = p.id AND pm.user_id = $2
            ))
            GROUP BY p.id
        """, project_id, current_user["id"])
        
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # Get environments
        environments = await conn.fetch("""
            SELECT * FROM environments WHERE project_id = $1 ORDER BY name
        """, project_id)
        
        # Get recent builds
        builds = await conn.fetch("""
            SELECT * FROM builds WHERE project_id = $1 
            ORDER BY started_at DESC LIMIT 10
        """, project_id)
        
        return {
            "project": dict(project),
            "environments": [dict(env) for env in environments],
            "recent_builds": [dict(build) for build in builds]
        }
        
    finally:
        await conn.close()

@app.post("/api/projects/{project_id}/build")
async def trigger_build(project_id: int, build_request: BuildRequest, 
                       current_user: dict = Depends(get_current_user)):
    """Trigger build for project"""
    conn = await get_db_connection()
    try:
        # Get project
        project = await conn.fetchrow("""
            SELECT * FROM projects WHERE id = $1 AND (owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = $1 AND pm.user_id = $2
            ))
        """, project_id, current_user["id"])
        
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # Create build record
        build_id = await conn.fetchval("""
            INSERT INTO builds (
                project_id, branch, commit_hash, commit_message, author_name, author_email,
                status, created_by
            )
            VALUES ($1, $2, $3, $4, $5, $6, 'building', $7) RETURNING id
        """,
        project_id,
        build_request.branch,
        build_request.commit_hash,
        build_request.commit_message,
        build_request.author_name,
        build_request.author_email,
        current_user["id"])
        
        # Trigger build via CI/CD worker
        import httpx
        async with httpx.AsyncClient() as client:
            await client.post("http://cicd-worker:8080/build", json={
                "project_id": str(project_id),
                "branch": build_request.branch,
                "repository_url": project["repository_url"],
                "environment": build_request.environment,
                "build_id": str(build_id)
            })
        
        return {"build_id": build_id, "message": "Build triggered successfully"}
        
    finally:
        await conn.close()

@app.post("/api/projects/{project_id}/branches")
async def create_branch(project_id: int, branch: BranchCreate, current_user: dict = Depends(get_current_user)):
    """Create a new environment row representing a branch environment."""
    conn = await get_db_connection()
    try:
        project = await conn.fetchrow(
            """
            SELECT * FROM projects WHERE id = $1 AND (owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = $1 AND pm.user_id = $2
            ))
            """,
            project_id, current_user["id"]
        )
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        # Ensure unique per project
        exists = await conn.fetchrow("SELECT 1 FROM environments WHERE project_id=$1 AND name=$2", project_id, branch.name)
        if exists:
            raise HTTPException(status_code=400, detail="Branch/environment already exists")

        db_name = f"{project['name']}_{branch.name}"
        await conn.execute(
            """
            INSERT INTO environments (project_id, name, database_name, status)
            VALUES ($1, $2, $3, 'stopped')
            """,
            project_id, branch.name, db_name
        )
        return {"message": "Branch created", "environment": {"name": branch.name, "database_name": db_name, "status": "stopped"}}
    finally:
        await conn.close()

@app.delete("/api/projects/{project_id}/branches/{env_name}")
async def delete_branch(project_id: int, env_name: str, current_user: dict = Depends(get_current_user)):
    conn = await get_db_connection()
    try:
        project = await conn.fetchrow(
            """
            SELECT id FROM projects WHERE id = $1 AND (owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = $1 AND pm.user_id = $2
            ))
            """,
            project_id, current_user["id"]
        )
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        await conn.execute("DELETE FROM environments WHERE project_id=$1 AND name=$2", project_id, env_name)
        return {"message": "Branch deleted"}
    finally:
        await conn.close()

@app.post("/api/projects/{project_id}/snapshots")
async def take_snapshot(project_id: int, req: SnapshotRequest, current_user: dict = Depends(get_current_user)):
    conn = await get_db_connection()
    try:
        env = await conn.fetchrow("""
            SELECT e.*, p.name as project_name FROM environments e
            JOIN projects p ON p.id = e.project_id
            WHERE e.project_id=$1 AND e.name=$2
        """, project_id, req.environment)
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        file_path = f"/backups/{env['project_name']}_{env['name']}_{int(datetime.utcnow().timestamp())}.dump"
        backup_id = await conn.fetchval(
            """
            INSERT INTO backups (project_id, environment_id, backup_type, file_path, status, created_by)
            VALUES ($1, $2, 'full', $3, 'created', $4) RETURNING id
            """,
            project_id, env['id'], file_path, current_user['id']
        )
        return {"backup_id": backup_id, "file_path": file_path}
    finally:
        await conn.close()

@app.post("/api/projects/{project_id}/restore")
async def restore_snapshot(project_id: int, req: RestoreRequest, current_user: dict = Depends(get_current_user)):
    conn = await get_db_connection()
    try:
        env = await conn.fetchrow("SELECT * FROM environments WHERE project_id=$1 AND name=$2", project_id, req.environment)
        if not env:
            raise HTTPException(status_code=404, detail="Environment not found")
        # For now just mark status; actual restore would be done by worker
        await conn.execute("UPDATE environments SET status='restoring', updated_at=NOW() WHERE id=$1", env['id'])
        return {"message": "Restore started"}
    finally:
        await conn.close()

@app.get("/api/projects/{project_id}/builds")
async def get_builds(project_id: int, current_user: dict = Depends(get_current_user)):
    """Get builds for project"""
    conn = await get_db_connection()
    try:
        # Verify project access
        project = await conn.fetchrow("""
            SELECT id FROM projects WHERE id = $1 AND (owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = $1 AND pm.user_id = $2
            ))
        """, project_id, current_user["id"])
        
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # Get builds
        builds = await conn.fetch("""
            SELECT b.*, u.username as created_by_username
            FROM builds b
            LEFT JOIN users u ON b.created_by = u.id
            WHERE b.project_id = $1
            ORDER BY b.started_at DESC
        """, project_id)
        
        return [dict(build) for build in builds]
        
    finally:
        await conn.close()

@app.get("/api/projects/{project_id}/deployments")
async def list_deployments(project_id: int, current_user: dict = Depends(get_current_user)):
    """Get deployments for project"""
    conn = await get_db_connection()
    try:
        # Verify access
        project = await conn.fetchrow(
            """
            SELECT id FROM projects WHERE id = $1 AND (owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = $1 AND pm.user_id = $2
            ))
            """,
            project_id, current_user["id"],
        )
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        # Fetch deployments with joins
        deployments = await conn.fetch(
            """
            SELECT d.*, b.branch, b.id as build_id, e.name as environment_name, u.username as deployed_by_username
            FROM deployments d
            LEFT JOIN builds b ON d.build_id = b.id
            LEFT JOIN environments e ON d.environment_id = e.id
            LEFT JOIN users u ON d.deployed_by = u.id
            WHERE b.project_id = $1
            ORDER BY d.deployed_at DESC NULLS LAST
            """,
            project_id,
        )
        return [dict(row) for row in deployments]
    finally:
        await conn.close()

@app.post("/api/projects/{project_id}/deploy")
async def deploy_build(project_id: int, deployment: DeploymentRequest,
                      current_user: dict = Depends(get_current_user)):
    """Deploy build to environment"""
    conn = await get_db_connection()
    try:
        # Verify project access
        project = await conn.fetchrow("""
            SELECT * FROM projects WHERE id = $1 AND (owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = $1 AND pm.user_id = $2
            ))
        """, project_id, current_user["id"])
        
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        
        # Get build
        build = await conn.fetchrow("""
            SELECT * FROM builds WHERE id = $1 AND project_id = $2
        """, deployment.build_id, project_id)
        
        if not build:
            raise HTTPException(status_code=404, detail="Build not found")
        
        # Get environment
        environment = await conn.fetchrow("""
            SELECT * FROM environments WHERE project_id = $1 AND name = $2
        """, project_id, deployment.environment)
        
        if not environment:
            raise HTTPException(status_code=404, detail="Environment not found")
        
        # Create deployment record
        deployment_id = await conn.fetchval("""
            INSERT INTO deployments (build_id, environment_id, status, deployed_by)
            VALUES ($1, $2, 'deploying', $3) RETURNING id
        """, deployment.build_id, environment["id"], current_user["id"])
        
        # Trigger deployment via CI/CD worker
        import httpx
        async with httpx.AsyncClient() as client:
            await client.post("http://cicd-worker:8080/deploy", json={
                "project_id": str(project_id),
                "build_id": str(deployment.build_id),
                "environment": deployment.environment
            })
        
        return {"deployment_id": deployment_id, "message": "Deployment started"}
        
    finally:
        await conn.close()

@app.get("/api/builds/{build_id}/logs")
async def get_build_logs(build_id: int, current_user: dict = Depends(get_current_user)):
    """Get build logs"""
    conn = await get_db_connection()
    try:
        # Get build and verify access
        build = await conn.fetchrow("""
            SELECT b.*, p.name as project_name
            FROM builds b
            JOIN projects p ON b.project_id = p.id
            WHERE b.id = $1 AND (p.owner_id = $2 OR EXISTS (
                SELECT 1 FROM project_members pm 
                WHERE pm.project_id = p.id AND pm.user_id = $2
            ))
        """, build_id, current_user["id"])
        
        if not build:
            raise HTTPException(status_code=404, detail="Build not found")
        
        # Get logs from Redis
        logs = redis_client.get(f"build_logs:{build_id}")
        if logs:
            return {"logs": logs.decode()}
        else:
            return {"logs": "No logs available"}
        
    finally:
        await conn.close()

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}

@app.post("/api/projects/auto-create")
async def create_project_with_github(project: ProjectAutoCreate, current_user: dict = Depends(get_current_user)):
    """Create a GitHub repository in the authenticated user's account and a local project record."""
    # Fetch user's stored GitHub token
    conn = await get_db_connection()
    try:
        user_row = await conn.fetchrow("SELECT github_token FROM users WHERE id=$1", current_user["id"])
    finally:
        await conn.close()
    github_token = (user_row or {}).get("github_token") if user_row is not None else None
    if not github_token:
        raise HTTPException(status_code=400, detail="Connect your GitHub account first via GitHub Login")

    # Create GitHub repo
    import httpx
    async with httpx.AsyncClient(base_url="https://api.github.com") as client:
        repo_payload = {
            "name": project.name,
            "private": project.private,
            "auto_init": True,
            "description": project.description or ""
        }
        repo_resp = await client.post(
            "/user/repos",
            json=repo_payload,
            headers={"Authorization": f"token {github_token}", "Accept": "application/vnd.github+json"}
        )
        if repo_resp.status_code not in (200, 201):
            try:
                err = repo_resp.json()
                msg = err.get("message")
            except Exception:
                msg = repo_resp.text
            raise HTTPException(status_code=500, detail=f"GitHub repo create failed: {msg}")
        repo = repo_resp.json()
        repo_url = repo.get("clone_url") or repo.get("html_url")

    # Create local project
    conn = await get_db_connection()
    try:
        project_id = await conn.fetchval(
            """
            INSERT INTO projects (name, description, repository_url, owner_id)
            VALUES ($1, $2, $3, $4) RETURNING id
            """,
            project.name, project.description or "", repo_url, current_user["id"]
        )

        # Default environments
        for env in ["dev", "staging", "production"]:
            await conn.execute(
                """
                INSERT INTO environments (project_id, name, database_name, status)
                VALUES ($1, $2, $3, 'stopped')
                """,
                project_id, env, f"{project.name}_{env}"
            )

        return {"id": project_id, "repository_url": repo_url}
    finally:
        await conn.close()

@app.post("/webhooks/github")
async def github_webhook(payload: GitHubWebhook, x_hub_signature_256: Optional[str] = Header(default=None)):
    """Minimal GitHub webhook handler for push events.
    Creates a 'building' build on the first project for now (demo behavior).
    """
    # In production: validate signature using secret
    branch = None
    if payload.ref and payload.ref.startswith("refs/heads/"):
        branch = payload.ref.split("/", 2)[2]
    commit = payload.after or (payload.head_commit or {}).get('id')
    message = (payload.head_commit or {}).get('message')
    author = (payload.head_commit or {}).get('author') or {}
    author_name = author.get('name')
    author_email = author.get('email')

    if not branch:
        return {"status": "ignored"}

    conn = await get_db_connection()
    try:
        # Demo: pick first project
        project = await conn.fetchrow("SELECT id FROM projects ORDER BY id LIMIT 1")
        if not project:
            return {"status": "no_project"}
        await conn.execute(
            """
            INSERT INTO builds (project_id, branch, commit_hash, commit_message, author_name, author_email, status)
            VALUES ($1, $2, $3, $4, $5, $6, 'building')
            """,
            project['id'], branch, commit, message, author_name, author_email
        )
        return {"status": "queued", "project_id": project['id'], "branch": branch}
    finally:
        await conn.close()

@app.websocket("/ws/builds/{build_id}/logs")
async def build_logs_ws(websocket: WebSocket, build_id: int):
    await websocket.accept()
    try:
        last = None
        while True:
            logs = redis_client.get(f"build_logs:{build_id}")
            if logs:
                text = logs.decode()
                if text != last:
                    await websocket.send_text(text)
                    last = text
            await asyncio.sleep(1)
    except Exception:
        await websocket.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
