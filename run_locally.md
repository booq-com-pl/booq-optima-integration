# Running Booq Optima Locally

This guide provides instructions for building and running the Booq Optima project locally using Docker.

## Prerequisites

- Docker installed and running
- Git repository cloned locally
- GitHub credentials for authenticating with GitHub Container Registry (ghcr.io)

## Setup Environment Variables

Before building or pushing the image, you need to authenticate with GitHub Container Registry.

### Option 1: Using GitHub Personal Access Token (PAT)

1. Create a Personal Access Token on GitHub:
   - Go to GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic)
   - Click "Generate new token (classic)"
   - Select scopes: `write:packages`, `read:packages`
   - Copy the generated token

2. Export environment variables:
   ```bash
   export GITHUB_USER=your_github_username
   export GITHUB_TOKEN=your_github_pat_token
   ```

### Option 2: Using GitHub CLI (Recommended)

If you have GitHub CLI installed:

```bash
export GITHUB_USER=$(gh auth status --show-token 2>&1 | grep "Logged in" | awk '{print $3}')
export GITHUB_TOKEN=$(gh auth token)
```

## Building the Docker Image

### Build locally without pushing:

```bash
docker build -t booq-optima:latest .
```

### Build and push using the build script:

1. Set up environment variables (see above)
2. Run the build script:
   ```bash
   ./build.sh
   ```

The script will:
- Authenticate with GitHub Container Registry
- Build the image with commit SHA tag
- Push both the commit SHA tag and `latest` tag to `ghcr.io/booq-com-pl/booq-optima`

## Running the Container Locally

### Basic run (logs to stdout):

```bash
docker run --rm ghcr.io/booq-com-pl/booq-optima:latest
```

### Run with persistent logs:

```bash
mkdir -p /tmp/booq-optima-logs
docker run --rm \
  -v /tmp/booq-optima-logs:/app/logs \
  ghcr.io/booq-com-pl/booq-optima:latest
```

Logs will be saved to `/tmp/booq-optima-logs/app.log`

### Run with environment variables from .env file:

```bash
docker run --rm \
  -v /tmp/booq-optima-logs:/app/logs \
  --env-file .env \
  ghcr.io/booq-com-pl/booq-optima:latest
```

### Run with specific tag:

```bash
docker run --rm \
  -v /tmp/booq-optima-logs:/app/logs \
  ghcr.io/booq-com-pl/booq-optima:commit_sha_here
```

## Environment Configuration

The application requires environment variables to be set. Create a `.env` file in the project root:

```env
MSSQL_HOST=your_mssql_host
MSSQL_PORT=1433
MSSQL_USER=your_username
MSSQL_PASSWORD=your_password
MSSQL_DATABASE=your_database
MSSQL_ODBC_DRIVER=ODBC Driver 18 for SQL Server
MSSQL_ENCRYPT=no
MSSQL_TRUST_SERVER_CERTIFICATE=yes
MSSQL_TIMEOUT_SECONDS=10
```

Pass this to the container with `--env-file .env`

## Viewing Logs

After running with persistent logs:

```bash
# View logs
tail -f /tmp/booq-optima-logs/app.log

# Or list all log files
ls -lah /tmp/booq-optima-logs/
```

## Debugging

### Run a shell inside the container:

```bash
docker run --rm -it \
  -v /tmp/booq-optima-logs:/app/logs \
  --entrypoint /bin/bash \
  ghcr.io/booq-com-pl/booq-optima:latest
```

### Check image details:

```bash
docker inspect ghcr.io/booq-com-pl/booq-optima:latest
```

### View image history:

```bash
docker history ghcr.io/booq-com-pl/booq-optima:latest
```

## Development Workflow

1. Make changes to code in `src/`
2. Update `requirements.txt` if adding dependencies
3. Build image locally:
   ```bash
   docker build -t booq-optima:dev .
   ```
4. Test locally:
   ```bash
   docker run --rm -v /tmp/logs:/app/logs --env-file .env booq-optima:dev
   ```
5. Commit and push changes
6. Run `./build.sh` to build and push to registry

## Troubleshooting

### Docker authentication fails
- Ensure `GITHUB_TOKEN` and `GITHUB_USER` are set correctly
- Check token permissions include `write:packages`
- Try logging in manually: `echo $GITHUB_TOKEN | docker login ghcr.io -u $GITHUB_USER --password-stdin`

### Application exits immediately
- Check logs at `/app/logs/app.log` inside the container
- Run with `--entrypoint /bin/bash` to debug interactively
- Ensure all required environment variables are set

### Container can't connect to MSSQL
- Verify network connectivity to MSSQL server
- Check credentials in environment variables
- Ensure ODBC driver is compatible
- Try running with `--network host` on Linux or appropriate network mode

## CI/CD Integration

The GitHub Actions workflow (`run-booq-optima.yml`) automatically:
- Triggers on push to `main` branch or manual dispatch
- Authenticates with ghcr.io using repository secrets
- Pulls the image with the commit SHA tag
- Creates `/var/log/booq-optima` on the runner
- Runs the container with persistent logs
- Preserves logs for debugging on the `zabbix` self-hosted runner
