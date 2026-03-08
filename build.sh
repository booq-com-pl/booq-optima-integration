#!/bin/bash

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
REGISTRY="ghcr.io"
OWNER="booq-com-pl"
REPO="booq-optima-integration"
IMAGE_NAME="$REPO"

# Get the commit short SHA
COMMIT_SHA=$(git rev-parse --short HEAD)
if [ -z "$COMMIT_SHA" ]; then
    echo -e "${RED}Error: Could not get commit SHA. Are you in a git repository?${NC}"
    exit 1
fi

# Validate GitHub username used for registry authentication
if [ -z "$GITHUB_USER" ]; then
    echo -e "${RED}Error: GITHUB_USER environment variable is not set${NC}"
    echo -e "${YELLOW}Please set your GitHub username:${NC}"
    echo "export GITHUB_USER=your_github_username"
    exit 1
fi

# OCI source label used by GHCR to associate the image with the repository
SOURCE_LABEL="https://github.com/${OWNER}/${REPO}"

# Full image name with tag
IMAGE_FULL="${REGISTRY}/${OWNER}/${IMAGE_NAME}:${COMMIT_SHA}"
IMAGE_LATEST="${REGISTRY}/${OWNER}/${IMAGE_NAME}:latest"

echo -e "${YELLOW}Authenticating with GitHub Container Registry...${NC}"

# Check if GitHub token is provided
if [ -z "$GITHUB_TOKEN" ]; then
    echo -e "${RED}Error: GITHUB_TOKEN environment variable is not set${NC}"
    echo -e "${YELLOW}Please set your GitHub token:${NC}"
    echo "export GITHUB_TOKEN=your_github_token"
    exit 1
fi

# Login to ghcr.io
if echo "$GITHUB_TOKEN" | docker login -u "$GITHUB_USER" --password-stdin "$REGISTRY"; then
    echo -e "${GREEN}Successfully authenticated with $REGISTRY${NC}"
else
    echo -e "${RED}Error: Failed to authenticate with $REGISTRY${NC}"
    exit 1
fi

echo ""
echo -e "${YELLOW}Building Docker image...${NC}"
echo "Image: $IMAGE_FULL"

# Build the Docker image with OCI labels so GHCR can associate it with the repository
if docker build \
    --label "org.opencontainers.image.source=${SOURCE_LABEL}" \
    --label "org.opencontainers.image.revision=${COMMIT_SHA}" \
    -t "$IMAGE_FULL" \
    -t "$IMAGE_LATEST" \
    .; then
    echo -e "${GREEN}Docker image built successfully!${NC}"
else
    echo -e "${RED}Error: Failed to build Docker image${NC}"
    exit 1
fi

echo ""
echo -e "${YELLOW}Pushing Docker image to registry...${NC}"
echo "Registry: $REGISTRY"
echo "Owner: $OWNER"
echo "Image: $IMAGE_NAME"
echo "Commit SHA: $COMMIT_SHA"

# Push both tags
if docker push "$IMAGE_FULL"; then
    echo -e "${GREEN}Image pushed successfully: $IMAGE_FULL${NC}"
else
    echo -e "${RED}Error: Failed to push image with commit tag${NC}"
    exit 1
fi

if docker push "$IMAGE_LATEST"; then
    echo -e "${GREEN}Latest tag pushed successfully: $IMAGE_LATEST${NC}"
else
    echo -e "${RED}Warning: Failed to push latest tag (this may not be critical)${NC}"
fi

echo ""
echo -e "${GREEN}Build and push completed successfully!${NC}"
echo "Image: $IMAGE_FULL"
echo "Latest: $IMAGE_LATEST"
echo "Repository source label: $SOURCE_LABEL"
