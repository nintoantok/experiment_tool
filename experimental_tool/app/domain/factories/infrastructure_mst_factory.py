from datetime import datetime
from typing import Optional, Dict, Any
from uuid import uuid4
from app.core.enum import DeploymentStatusEnum, EnvironmentEnum


def make_infrastructure_mst_s3(
    identifier: str,
    tenant_code: str,
    application_code: str,
    environment: EnvironmentEnum,
    region: str,
    infrastructuretype_ref_code: str,
    infra_vendor_accounts_mst_code: str,
    resource_group_mst_code: Optional[str] = None,
    infra_status: DeploymentStatusEnum = DeploymentStatusEnum.INITIATED,
    gitops_workflow_id: Optional[int] = None,
    resource_identifier: Optional[str] = None,
    infra_status_updated_by: Optional[str] = None
) -> Dict[str, Any]:
    """
    Factory to build an InfrastructureMst domain object for S3 buckets.

    Args:
        identifier: S3 bucket name/identifier
        tenant_code: Tenant code (from JWT or request)
        application_code: Application code
        environment: Environment enum (dev, staging, prod)
        region: AWS region (e.g., "ap-south-1")
        infrastructuretype_ref_code: Infrastructure type code (e.g., "s3_infrastructuretype_ref")
        infra_vendor_accounts_mst_code: Vendor account code (e.g., "aws_vance_dev")
        resource_group_mst_code: Optional resource group code
        infra_status: Initial deployment status (default: INITIATED)
        gitops_workflow_id: Optional workflow ID if linking to existing workflow
        resource_identifier: Optional AWS ARN (set after vendor creation)
        infra_status_updated_by: Optional user/system that created this resource

    Returns:
        Dictionary ready for repository.create()

    Example:
        bucket_data = make_infrastructure_mst_s3(
            identifier="my-app-logs",
            tenant_code="vance",
            application_code="payment_app",
            environment=EnvironmentEnum.DEV,
            region="ap-south-1",
            infrastructuretype_ref_code="s3_infrastructuretype_ref",
            infra_vendor_accounts_mst_code="aws_vance_dev",
            creation_status=DeploymentStatusEnum.INITIATED
        )
        bucket = await repo.create(**bucket_data)

    This isolates object creation logic (like defaults, code generation, and derived fields)
    from the repository and service layers.
    """
    # Generate unique code for this infrastructure resource
    infra_code = f"INFRA_S3_{uuid4().hex[:8].upper()}"

    # Build descriptive name
    name = f"S3 Bucket - {identifier}"

    # Build locator JSONB with bucket details
    locator = {
        "bucket_name": identifier,
        "region": region
    }

    # resource_group_mst_code is optional - can be None
    # The infrastructure_mst table allows NULL for resource_group_mst_code

    # Return dictionary for repository create method
    infrastructure_data = {
        "code": infra_code,
        "name": name,
        "description": f"S3 bucket {identifier} in {region} for {tenant_code}/{application_code}",
        # Foreign Keys (Required)
        "infrastructuretype_ref_code": infrastructuretype_ref_code,
        "infra_vendor_accounts_mst_code": infra_vendor_accounts_mst_code,
        "resource_group_mst_code": resource_group_mst_code,
        "tenants_mst_code": tenant_code,
        "applications_mst_code": application_code,
        "environments_enum": environment,
        # Resource Identity
        "locator": locator,
        # GitOps Workflow Tracking
        "infra_status": infra_status,
        "infra_status_updated_by": infra_status_updated_by,
        "infra_status_updated_at": datetime.utcnow() if infra_status else None,
        "gitops_workflow_id": gitops_workflow_id,
        "resource_identifier": resource_identifier,
    }

    return infrastructure_data


def make_infrastructure_mst_sqs(
    identifier: str,
    tenant_code: str,
    application_code: str,
    environment: EnvironmentEnum,
    region: str,
    infrastructuretype_ref_code: str,
    infra_vendor_accounts_mst_code: str,
    resource_group_mst_code: Optional[str] = None,
    infra_status: DeploymentStatusEnum = DeploymentStatusEnum.INITIATED,
    gitops_workflow_id: Optional[int] = None,
    resource_identifier: Optional[str] = None,
    infra_status_updated_by: Optional[str] = None
) -> Dict[str, Any]:
    """
    Factory to build an InfrastructureMst domain object for SQS queues.

    Args:
        identifier: SQS queue name/identifier
        tenant_code: Tenant code (from JWT or request)
        application_code: Application code
        environment: Environment enum (dev, staging, prod)
        region: AWS region (e.g., "ap-south-1")
        infrastructuretype_ref_code: Infrastructure type code (e.g., "sqs_infrastructuretype_ref")
        infra_vendor_accounts_mst_code: Vendor account code (e.g., "aws_vance_dev")
        resource_group_mst_code: Optional resource group code
        infra_status: Initial deployment status (default: INITIATED)
        gitops_workflow_id: Optional workflow ID if linking to existing workflow
        resource_identifier: Optional AWS ARN (set after vendor creation)
        infra_status_updated_by: Optional user/system that created this resource

    Returns:
        Dictionary ready for repository.create()

    Example:
        queue_data = make_infrastructure_mst_sqs(
            identifier="core-queue-1",
            tenant_code="vance",
            application_code="payment_app",
            environment=EnvironmentEnum.DEV,
            region="ap-south-1",
            infrastructuretype_ref_code="sqs_infrastructuretype_ref",
            infra_vendor_accounts_mst_code="aws_vance_dev",
            infra_status=DeploymentStatusEnum.INITIATED
        )
        queue = await repo.create(**queue_data)

    This isolates object creation logic (like defaults, code generation, and derived fields)
    from the repository and service layers.
    """
    # Generate unique code for this infrastructure resource
    infra_code = f"INFRA_SQS_{uuid4().hex[:8].upper()}"

    # Build descriptive name
    name = f"SQS Queue - {identifier}"

    # Build locator JSONB with queue details
    locator = {
        "queue_name": identifier,
        "region": region
    }

    # resource_group_mst_code is optional - can be None
    # The infrastructure_mst table allows NULL for resource_group_mst_code

    # Return dictionary for repository create method
    infrastructure_data = {
        "code": infra_code,
        "name": name,
        "description": f"SQS queue {identifier} in {region} for {tenant_code}/{application_code}",
        # Foreign Keys (Required)
        "infrastructuretype_ref_code": infrastructuretype_ref_code,
        "infra_vendor_accounts_mst_code": infra_vendor_accounts_mst_code,
        "resource_group_mst_code": resource_group_mst_code,
        "tenants_mst_code": tenant_code,
        "applications_mst_code": application_code,
        "environments_enum": environment,
        # Resource Identity
        "locator": locator,
        # GitOps Workflow Tracking
        "infra_status": infra_status,
        "infra_status_updated_by": infra_status_updated_by,
        "infra_status_updated_at": datetime.utcnow() if infra_status else None,
        "gitops_workflow_id": gitops_workflow_id,
        "resource_identifier": resource_identifier,
    }

    return infrastructure_data
