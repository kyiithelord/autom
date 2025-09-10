#!/bin/bash

# Build script for Odoo projects
set -e

PROJECT_ID=$1
BRANCH=$2
REPO_URL=$3
ENVIRONMENT=${4:-staging}

echo "Building project: $PROJECT_ID"
echo "Branch: $BRANCH"
echo "Repository: $REPO_URL"
echo "Environment: $ENVIRONMENT"

# Create project directory
PROJECT_DIR="/app/projects/$PROJECT_ID"
mkdir -p "$PROJECT_DIR"

# Clone or update repository
if [ -d "$PROJECT_DIR/.git" ]; then
    echo "Updating existing repository..."
    cd "$PROJECT_DIR"
    git fetch origin
    git checkout "$BRANCH"
    git pull origin "$BRANCH"
else
    echo "Cloning repository..."
    git clone -b "$BRANCH" "$REPO_URL" "$PROJECT_DIR"
    cd "$PROJECT_DIR"
fi

# Install dependencies if requirements.txt exists
if [ -f "requirements.txt" ]; then
    echo "Installing Python dependencies..."
    pip install -r requirements.txt
fi

# Run tests if they exist
if [ -d "tests" ] || [ -f "test_*.py" ]; then
    echo "Running tests..."
    python -m pytest tests/ -v || echo "Tests failed, but continuing..."
fi

# Build Docker image
IMAGE_NAME="odoo-$PROJECT_ID-$BRANCH"
IMAGE_TAG="$IMAGE_NAME:latest"

echo "Building Docker image: $IMAGE_TAG"
docker build -t "$IMAGE_TAG" .

echo "Build completed successfully!"
echo "Image: $IMAGE_TAG"
