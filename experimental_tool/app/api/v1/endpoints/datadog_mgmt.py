from typing import Tuple
from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db, get_current_user_and_tenant
from app.db.models.user_mst_model import UserMstModel
from app.db.models.tenants_mst_model import TenantsMstModel
from app.services.datadog_mgmt_service import DatadogMgmtService
from app.schemas.datadog_schemas import (
    CreateDatadogAlertQuery,
    UpdateDatadogAlertQuery,
    GetAllDatadogAlertQueriesRequest,
    GetAllDatadogAlertQueriesResponse
)
from app.domain.validators.datadog_mgmt_rules import DatadogValidationError

router = APIRouter()


@router.post("/create-datadog-alert-query", summary="Create Datadog Alert Query Template")
async def create_datadog_alert_query(
    data: CreateDatadogAlertQuery,
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Create a new Datadog alert query template.

    Security:
        - JWT authentication required

    This endpoint creates a query template that will be used to generate
    Datadog monitors dynamically based on infrastructure type, alert type,
    and signal kind.

    **Request Body:**
    - `code`: Unique query code (e.g., 'ec2_cpu_metric')
    - `name`: Human-readable name (e.g., 'EC2 CPU Utilization Query')
    - `infrastructuretype_ref_code`: Infrastructure type code (e.g., 'ec2', 'rds')
    - `alerttype_ref_code`: Alert type code (e.g., 'cpu_util', 'memory_util')
    - `signal_kind`: Signal kind enum ('metric', 'log', 'trace', 'event')
    - `query_template`: Datadog query with placeholders (e.g., `avg(last_{{window}}m):avg:aws.ec2.cpuutilization{service:{{service_name}}} {{operator}} {{threshold}}`)
    - `description`: Optional description
    - `is_active`: Whether template is active (default: true)

    **Placeholders supported in query_template:**
    - `{{window}}`: Evaluation window in minutes
    - `{{service_name}}`: Service name/tag
    - `{{operator}}`: Comparison operator (>, <, >=, <=, ==)
    - `{{threshold}}`: Alert threshold value

    **Response:**
    ```json
    {
        "status": "success",
        "message": "Datadog alert query template created successfully",
        "query": {
            "id": 1,
            "code": "ec2_cpu_metric",
            "name": "EC2 CPU Utilization Query",
            ...
        }
    }
    ```

    **Raises:**
    - `400`: Code already exists or invalid combination
    - `404`: Infrastructure type or alert type not found
    - `422`: Validation error
    - `500`: Internal server error
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 CREATE DATADOG ALERT QUERY - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Query Code: {data.code}")
        print(f"   Infrastructure Type: {data.infrastructuretype_ref_code}")
        print(f"   Alert Type: {data.alerttype_ref_code}")
        print("="*80 + "\n")

        service = DatadogMgmtService(db)
        result = await service.create_datadog_alert_query(data)
        return result
    except HTTPException:
        raise
    except DatadogValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        # Check if it's a "not found" error
        if "not found" in str(e).lower():
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post(
    "/get-all-datadog-alert-queries",
    response_model=GetAllDatadogAlertQueriesResponse,
    summary="Get All Datadog Alert Query Templates"
)
async def get_all_datadog_alert_queries(
    data: GetAllDatadogAlertQueriesRequest,
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
) -> GetAllDatadogAlertQueriesResponse:
    """
    Get all Datadog alert query templates with optional filtering and pagination.

    Security:
        - JWT authentication required

    This endpoint retrieves all query templates used to generate Datadog monitors.
    Supports filtering by infrastructure type, alert type, signal kind, and active status.

    **Request Body:**
    - `infrastructuretype_ref_code`: Filter by infrastructure type (e.g., 'ec2', 'rds', 'lambda')
    - `alerttype_ref_code`: Filter by alert type (e.g., 'cpu_util', 'http_4xx_rate')
    - `signal_kind`: Filter by signal kind ('metric', 'log', 'trace', 'event')
    - `is_active`: Filter by active status (true/false)
    - `skip`: Pagination offset (default: 0)
    - `limit`: Page size (default: 100, max: 500)

    **Response:**
    ```json
    {
        "total": 25,
        "skip": 0,
        "limit": 100,
        "queries": [
            {
                "id": 1,
                "code": "ec2_cpu_metric",
                "name": "EC2 CPU Utilization Query",
                "infrastructuretype_ref_code": "ec2",
                "alerttype_ref_code": "cpu_util",
                "signal_kind": "metric",
                "query_template": "avg(last_{{window}}m):avg:aws.ec2.cpuutilization{service:{{service_name}}} {{operator}} {{threshold}}",
                "is_active": true,
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": null
            }
        ]
    }
    ```

    **Examples:**
    ```
    # Get all queries
    POST /api/v1/datadog-mgmt/get-all-datadog-alert-queries
    Body: {}

    # Filter by EC2
    POST /api/v1/datadog-mgmt/get-all-datadog-alert-queries
    Body: {"infrastructuretype_ref_code": "ec2"}

    # Get only metrics
    POST /api/v1/datadog-mgmt/get-all-datadog-alert-queries
    Body: {"signal_kind": "metric"}

    # With pagination
    POST /api/v1/datadog-mgmt/get-all-datadog-alert-queries
    Body: {"skip": 0, "limit": 50}
    ```

    **Raises:**
    - `400`: Invalid signal_kind value
    - `422`: Validation error
    - `500`: Internal server error
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 GET ALL DATADOG ALERT QUERIES - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Infrastructure Filter: {data.infrastructuretype_ref_code if data.infrastructuretype_ref_code else 'All'}")
        print(f"   Alert Type Filter: {data.alerttype_ref_code if data.alerttype_ref_code else 'All'}")
        print("="*80 + "\n")

        service = DatadogMgmtService(db)
        result = await service.get_all_datadog_alert_queries(
            infrastructuretype_ref_code=data.infrastructuretype_ref_code,
            alerttype_ref_code=data.alerttype_ref_code,
            signal_kind=data.signal_kind,
            is_active=data.is_active,
            skip=data.skip,
            limit=data.limit
        )
        return GetAllDatadogAlertQueriesResponse(**result)
    except HTTPException:
        raise
    except DatadogValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/update-datadog-alert-query/{query_code}", summary="Update Datadog Alert Query Template")
async def update_datadog_alert_query(
    query_code: str,
    data: UpdateDatadogAlertQuery,
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Update an existing Datadog alert query template.

    Security:
        - JWT authentication required

    This endpoint allows partial updates to a query template. Only fields
    provided in the request body will be updated. Immutable fields like
    code, infrastructuretype_ref_code, alerttype_ref_code, and signal_kind
    cannot be updated.

    **Path Parameters:**
    - `query_code`: Unique code of the query to update (e.g., 'ec2_cpu_metric')

    **Request Body (all optional):**
    - `name`: Updated human-readable name
    - `description`: Updated description (or null to clear)
    - `query_template`: Updated Datadog query with placeholders
    - `is_active`: Updated active status (true/false)

    **Response:**
    ```json
    {
        "status": "success",
        "message": "Datadog alert query template updated successfully",
        "query": {
            "id": 1,
            "code": "ec2_cpu_metric",
            "name": "Updated EC2 CPU Utilization Query",
            "description": "Updated description",
            "infrastructuretype_ref_code": "ec2",
            "alerttype_ref_code": "cpu_util",
            "signal_kind": "metric",
            "query_template": "avg(last_{{window}}m):avg:aws.ec2.cpuutilization{service:{{service_name}}} {{operator}} {{threshold}}",
            "is_active": false,
            "created_at": "2024-01-01T00:00:00Z",
            "updated_at": "2024-01-02T10:30:00Z"
        }
    }
    ```

    **Examples:**
    ```
    # Update only the name
    PUT /api/v1/datadog-mgmt/update-datadog-alert-query/ec2_cpu_metric
    Body: {"name": "New Name"}

    # Deactivate a query
    PUT /api/v1/datadog-mgmt/update-datadog-alert-query/ec2_cpu_metric
    Body: {"is_active": false}

    # Update multiple fields
    PUT /api/v1/datadog-mgmt/update-datadog-alert-query/ec2_cpu_metric
    Body: {
        "name": "New Name",
        "description": "New description",
        "is_active": false
    }
    ```

    **Raises:**
    - `400`: No fields provided for update
    - `404`: Query with given code not found or has been deleted
    - `422`: Validation error (empty strings not allowed)
    - `500`: Internal server error
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log authenticated access
        print("\n" + "="*80)
        print("🔍 UPDATE DATADOG ALERT QUERY - AUTHENTICATED ACCESS")
        print(f"   User Code: {user.code}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Query Code: {query_code}")
        print(f"   Update Data: {data}")
        print("="*80 + "\n")

        service = DatadogMgmtService(db)
        result = await service.update_datadog_alert_query(query_code, data)
        return result
    except HTTPException:
        raise
    except DatadogValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        # Check if it's a "not found" error
        if "not found" in str(e).lower():
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
