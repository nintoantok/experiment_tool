from typing import Tuple, Optional
from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.services.resource_group_mst_service import ResourceGroupMstService
from app.api.dependencies import get_db, get_current_user_and_tenant
from app.db.models.user_mst_model import UserMstModel
from app.db.models.tenants_mst_model import TenantsMstModel

router = APIRouter()


@router.get("/get-all-resource-groups", summary="Get All Resource Groups")
async def get_all_resource_groups(
    application_code: Optional[str] = Query(None, description="Optional application code filter"),
    skip: int = Query(0, ge=0, description="Pagination offset"),
    limit: int = Query(100, ge=1, le=500, description="Page size"),
    user_and_tenant: Tuple[UserMstModel, TenantsMstModel] = Depends(get_current_user_and_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Get all resource groups for a tenant with optional application filter.

    This endpoint retrieves all resource groups with complete information,
    typically used for populating dropdown lists in UI forms.

    Security:
        - JWT authentication required
        - Tenant isolation enforced: only returns resource groups for authenticated user's tenant
        - tenant_code automatically injected from JWT token

    **Query Parameters:**
    - `application_code` (optional): Filter by application code
    - `skip` (optional): Pagination offset (default: 0)
    - `limit` (optional): Page size (default: 100, max: 500)

    **Response:**
    ```json
    {
        "total": 10,
        "skip": 0,
        "limit": 100,
        "resource_groups": [
            {
                "id": "uuid",
                "code": "rg_001",
                "name": "Production Resources",
                "kind": "service",
                "applications_mst_code": "app_001",
                "application_name": "My Application",
                "tenants_mst_code": "tenant_001",
                "is_active": true,
                "created_at": "2024-01-01T00:00:00",
                "updated_at": "2024-01-01T00:00:00"
            }
        ]
    }
    ```

    **Use Case:**
    - Populate dropdown in "Create Monitoring Policy Override" modal
    - Filter resource groups by application
    - Display resource groups with application context

    **Security:**
    - Enforces tenant isolation - only returns resource groups for authenticated user's tenant

    **Returns:**
    - `total`: Total count of resource groups
    - `skip`: Pagination offset used
    - `limit`: Page size used
    - `resource_groups`: List of objects with resource group details

    **Raises:**
    - `400`: Bad request (validation error)
    - `500`: Internal server error
    """
    try:
        # Extract authenticated user and tenant from JWT
        user, tenant = user_and_tenant

        # DEBUG: Log tenant isolation
        print("\n" + "="*80)
        print("🔍 GET ALL RESOURCE GROUPS - TENANT ISOLATION CHECK")
        print(f"   User Code: {user.code}")
        print(f"   User Email: {user.email_id}")
        print(f"   Tenant Code: {tenant.code}")
        print(f"   Tenant Name: {tenant.name}")
        print(f"   Application Filter: {application_code}")
        print("="*80 + "\n")

        service = ResourceGroupMstService(db)
        result = await service.get_all_resource_groups(
            tenant_code=tenant.code,
            application_code=application_code,
            skip=skip,
            limit=limit
        )

        return {
            "total": result["total"],
            "skip": skip,
            "limit": limit,
            "resource_groups": result["resource_groups"]
        }
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
