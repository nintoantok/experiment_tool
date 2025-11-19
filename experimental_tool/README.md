# ObsTool Backend API

A FastAPI-based backend service for managing observability alerts and monitoring configurations.
Supports multiple features.

## Table of Contents

- [Features](#features)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Running the Application](#running-the-application)
- [API Documentation](#api-documentation)
- [Database Setup](#database-setup)
- [API Endpoints](#api-endpoints)
- [Development](#development)
- [Docker Deployment](#docker-deployment)
- [Troubleshooting](#troubleshooting)

## Features

- RESTful API for managing observability alerts
- Service and infrastructure management
- Datadog integration for alert synchronization
- Async database operations with PostgreSQL
- Comprehensive alert policy management
- Multi-tenant support
- AI-powered chat assistant for AWS S3 bucket configuration
- Template-based Terragrunt code generation
- Conversational infrastructure provisioning with LangGraph workflows

## Tech Stack

- **Framework**: FastAPI 0.109.0
- **Server**: Uvicorn 0.27.0
- **Database**: PostgreSQL 16
- **ORM**: SQLAlchemy 2.0.25 (with async support)
- **Database Driver**: asyncpg 0.29.0
- **Validation**: Pydantic 2.5.3
- **Migrations**: Alembic 1.13.1
- **AI/LLM**: LangChain, LangGraph, OpenAI GPT-4
- **Template Engine**: Python string.Template for Terragrunt generation
- **Containerization**: Docker & Docker Compose

## Prerequisites

- Python 3.9 or higher
- PostgreSQL 12 or higher
- pip or poetry for package management
- Docker (optional, for containerized deployment)

## Installation

### Manual Installation

```bash
# Create virtual environment
python3 -m venv venv

# Activate virtual environment
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

## Configuration

### Environment Variables

Create a `.env` file in the project root with the following variables:

```env
# Database Configuration
DB_USER=postgres
DB_PASSWORD=your_password
DB_HOST=localhost
DB_PORT=5432
DB_NAME=app_db

# Datadog Integration (optional)
DATADOG_API_KEY=your_datadog_api_key
DATADOG_APP_KEY=your_datadog_app_key
DATADOG_BASE_URL=https://api.datadoghq.com/api/v1/monitor

# OpenAI Configuration (for Chat API)
OPENAI_API_KEY=sk-your-openai-api-key-here
OPENAI_MODEL=gpt-4  # or gpt-3.5-turbo
OPENAI_TEMPERATURE=0.7
```

### Database Connection

The application uses the following connection string format:
```
postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}
```

## Running the Application

### Development Mode (with hot reload)

```bash
# Activate virtual environment
source venv/bin/activate

# Run with uvicorn
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Production Mode

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Using the Startup Script

```bash
./start.sh
```

The server will start at: `http://localhost:8000`

## API Documentation

Once the server is running, access the interactive API documentation:

- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc
- **OpenAPI Schema**: http://localhost:8000/openapi.json

### Health Check

```bash
curl http://localhost:8000/health
```

Response:
```json
{
  "status": "healthy",
  "version": "1.0.0"
}
```

## Database Setup

### 1. Create Database

```bash
# Connect to PostgreSQL
psql -U postgres

# Create database
CREATE DATABASE app_db;

# Exit psql
\q
```

### 2. Run Migrations (if using Alembic)

```bash
# Activate virtual environment
source venv/bin/activate

# Run migrations
alembic upgrade head
```

### 3. Seed Data (optional)

Load initial data using the provided SQL seed files:

```bash
# Connect to the database
psql -U postgres -d app_db

# Run seed files in order
\i seed_monitoring_policies.sql
\i seed_services_infrastructure.sql
\i seed_test_data.sql
```

## API Endpoints

### Base URL: `/api/v1`

#### Services

- `GET /api/v1/service/{id}` - Get service code by ID

**Example Request:**
```bash
curl http://localhost:8000/api/v1/service/SVC001
```

**Example Response:**
```json
{
  "id": "uuid-here",
  "service_code": "SVC001",
  "name": "My Service"
}
```

#### Alerts Management

- `POST /api/v1/alerts/create-alert` - Create a new alert
- `POST /api/v1/alerts/create-or-update-alert` - Upsert alert configuration
- `POST /api/v1/alerts/bulk-create-or-update-alerts` - Bulk upsert alerts
- `POST /api/v1/alerts/get-alerts-for-service` - Get all alerts for a service
- `POST /api/v1/alerts/enable-alerts-for-service` - Enable all alerts for a service

**Example: Get alerts for a service**
```bash
curl -X POST http://localhost:8000/api/v1/alerts/get-alerts-for-service \
  -H "Content-Type: application/json" \
  -d '{"services_code": "SVC001"}'
```

For detailed field references, see [docs/get_alerts_field_reference.md](docs/get_alerts_field_reference.md)

## Development

### Project Structure

```
obs_tool_backend/
├── app/
│   ├── main.py                 # FastAPI application entry point
│   ├── api/
│   │   └── v1/
│   │       ├── router.py       # API router configuration
│   │       └── endpoints/      # API endpoint handlers
│   │           ├── services.py
│   │           └── obs_alerts_mgmt.py
│   ├── core/
│   │   ├── config.py          # Configuration management
│   │   └── enum.py            # Enum definitions
│   ├── db/
│   │   ├── session.py         # Database session setup
│   │   └── models/            # SQLAlchemy models
│   ├── repository/            # Data access layer
│   ├── services/              # Business logic layer
│   ├── schemas/               # Pydantic schemas
│   ├── domain/                # Domain logic
│   ├── integrations/          # External integrations (Datadog)
│   └── dependencies.py        # Dependency injection
├── requirements.txt           # Python dependencies
├── .env                       # Environment variables
├── start.sh                   # Startup script
├── Dockerfile                 # Docker configuration
├── docker-compose.yml         # Docker Compose configuration
└── README.md                  # This file
```

### Adding a New Endpoint

1. **Create endpoint file** in `app/api/v1/endpoints/your_endpoint.py`
2. **Define schemas** in `app/schemas/your_schema.py`
3. **Create repository** in `app/repository/your_repository.py`
4. **Add business logic** in `app/services/your_service.py` (optional)
5. **Register router** in `app/api/v1/router.py`

### Code Style

The project follows standard Python conventions:
- Use async/await for database operations
- Use Pydantic for data validation
- Use dependency injection for database sessions
- Follow FastAPI best practices

## Docker Deployment

### Using Docker Compose (Recommended)

```bash
# Build and start all services
docker-compose up -d

# View logs
docker-compose logs -f

# Stop services
docker-compose down

# Stop and remove volumes
docker-compose down -v
```

Services:
- **API**: http://localhost:8000
- **PostgreSQL**: localhost:5432
- **API Documentation**: http://localhost:8000/docs

### Building Docker Image Only

```bash
# Build the image
docker build -t obstool-backend .

# Run the container
docker run -p 8000:8000 --env-file .env obstool-backend
```

For detailed Docker instructions, see [DOCKER_README.md](DOCKER_README.md)

## Troubleshooting

### Database Connection Issues

```bash
# Test PostgreSQL connection
psql -U postgres -h localhost -p 5432

# Check if database exists
psql -U postgres -l | grep app_db

# Verify environment variables
cat .env
```

### Port Already in Use

```bash
# Find process using port 8000
lsof -ti:8000

# Kill the process
kill -9 $(lsof -ti:8000)

# Or use a different port
uvicorn app.main:app --port 8001
```

### Module Not Found Errors

```bash
# Ensure virtual environment is activated
source venv/bin/activate

# Reinstall dependencies
pip install -r requirements.txt --force-reinstall
```

### Docker Issues

```bash
# Remove all containers and volumes
docker-compose down -v

# Rebuild from scratch
docker-compose build --no-cache
docker-compose up -d

# Check container logs
docker-compose logs api
docker-compose logs db
```

### Database Migration Issues

```bash
# Check current migration status
alembic current

# Reset to specific revision
alembic downgrade <revision>

# Generate new migration
alembic revision --autogenerate -m "description"

# Apply migrations
alembic upgrade head
```

## CORS Configuration

CORS is configured to allow requests from:
- http://localhost:3000
- http://localhost:3001

To modify CORS settings, edit `app/main.py`:

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

## Testing

```bash
# Run with pytest (if tests are configured)
pytest

# Run specific test file
pytest tests/test_services.py

# Run with coverage
pytest --cov=app tests/
```

## Contributing

1. Create a feature branch
2. Make your changes
3. Ensure all tests pass
4. Submit a pull request

## License

[Add your license here]

## Support

For issues and questions, please refer to:
- API Documentation: http://localhost:8000/docs
- Field Reference: [docs/get_alerts_field_reference.md](docs/get_alerts_field_reference.md)
- Docker Guide: [DOCKER_README.md](DOCKER_README.md)
