#!/bin/bash

# Deploy script for Odoo instances
set -e

PROJECT_ID=$1
IMAGE_TAG=$2
ENVIRONMENT=${3:-staging}
CONTAINER_NAME="odoo-$PROJECT_ID-$ENVIRONMENT"

echo "Deploying project: $PROJECT_ID"
echo "Image: $IMAGE_TAG"
echo "Environment: $ENVIRONMENT"
echo "Container: $CONTAINER_NAME"

# Stop existing container if running
if docker ps -q -f name="$CONTAINER_NAME" | grep -q .; then
    echo "Stopping existing container..."
    docker stop "$CONTAINER_NAME"
    docker rm "$CONTAINER_NAME"
fi

# Create database if it doesn't exist
DB_NAME="${PROJECT_ID}_${ENVIRONMENT}"
echo "Creating database: $DB_NAME"

# Run new container
echo "Starting new container..."
docker run -d \
    --name "$CONTAINER_NAME" \
    --network odoo_network \
    -e HOST=postgres \
    -e USER=odoo \
    -e PASSWORD=odoo_password \
    -e DB_NAME="$DB_NAME" \
    -p 8069 \
    "$IMAGE_TAG"

# Get container port
CONTAINER_PORT=$(docker port "$CONTAINER_NAME" 8069 | cut -d: -f2)
INSTANCE_URL="http://localhost:$CONTAINER_PORT"

echo "Deployment completed successfully!"
echo "Instance URL: $INSTANCE_URL"
echo "Container: $CONTAINER_NAME"
echo "Port: $CONTAINER_PORT"
