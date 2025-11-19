from typing import Optional
from uuid import uuid4
from app.core.enum import EnvironmentEnum, AWSResourceTypeEnum


def make_aws_secret_parameter_record(
    tenant_code: str,
    service_code: str,
    resource_type: AWSResourceTypeEnum,
    full_resource_path: str,
    resource_arn: str,
    environment: EnvironmentEnum,
    secret_name: Optional[str] = None,
    description: Optional[str] = None,
    parameter_type: Optional[str] = None
) -> dict:
    """
    Factory to build an AWS Secret/Parameter record for database storage.

    Args:
        tenant_code: Tenant code
        service_code: Service code
        resource_type: Type of resource (secret or parameter)
        full_resource_path: Full path in AWS (e.g., tenant/env/region/service/name)
        resource_arn: AWS ARN of the resource
        environment: Environment (dev, staging, prod)
        secret_name: Optional secret/parameter name
        description: Optional description

    Returns:
        Dictionary containing fields ready for repository create method

    This isolates object creation logic from the repository and service layers.
    """
    # Generate unique code for this record
    record_code = str(uuid4())

    # Build description if not provided
    if not description:
        resource_label = "Secret" if resource_type == AWSResourceTypeEnum.secret else "Parameter"
        description = f"AWS {resource_label}: {full_resource_path}"

    # Return dictionary for repository create method
    record_data = {
        "code": record_code,
        "name": secret_name,  # Changed from: secret_name or "" - now allows None
        "description": description,
        "tenants_mst_code": tenant_code,
        "services_mst_code": service_code,
        "resource_type": resource_type,
        "full_resource_path": full_resource_path,
        "resource_arn": resource_arn,
        "environments_enum": environment,
        "parameter_type": parameter_type,  # NEW: Store parameter type (String, SecureString, StringList)
        "is_secret_deleted": False,  # NEW: Track deletion status
        "is_active": True,
        "is_deleted": False
    }

    return record_data


def make_secret_response(
    status: str,
    operation: str,
    vendor: str,
    secret_data: Optional[dict] = None,
    db_record: Optional[dict] = None,
    message: Optional[str] = None
) -> dict:
    """
    Factory to build a standardized secret operation response.

    Args:
        status: Operation status (success, error)
        operation: Operation type (fetched, created, updated, etc.)
        vendor: Vendor name (aws, gcp, azure)
        secret_data: Optional secret data from vendor
        db_record: Optional database record information
        message: Optional message

    Returns:
        Standardized response dictionary
    """
    response = {
        "status": status,
        "operation": operation,
        "vendor": vendor
    }

    if message:
        response["message"] = message

    if secret_data:
        response["secret"] = secret_data

    if db_record:
        response["database_record"] = db_record

    return response


def make_parameter_response(
    status: str,
    operation: str,
    vendor: str,
    parameter_data: Optional[dict] = None,
    db_record: Optional[dict] = None,
    message: Optional[str] = None
) -> dict:
    """
    Factory to build a standardized parameter operation response.

    Args:
        status: Operation status (success, error)
        operation: Operation type (fetched, created, updated, etc.)
        vendor: Vendor name (aws, gcp, azure)
        parameter_data: Optional parameter data from vendor
        db_record: Optional database record information
        message: Optional message

    Returns:
        Standardized response dictionary
    """
    response = {
        "status": status,
        "operation": operation,
        "vendor": vendor
    }

    if message:
        response["message"] = message

    if parameter_data:
        response["parameter"] = parameter_data

    if db_record:
        response["database_record"] = db_record

    return response


def make_error_response(
    operation: str,
    message: str,
    vendor: Optional[str] = None
) -> dict:
    """
    Factory to build a standardized error response.

    Args:
        operation: Operation type that failed
        message: Error message
        vendor: Optional vendor name

    Returns:
        Standardized error response dictionary
    """
    response = {
        "status": "error",
        "operation": operation,
        "message": message
    }

    if vendor:
        response["vendor"] = vendor

    return response
