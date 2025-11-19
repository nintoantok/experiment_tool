import boto3
import json
from typing import Dict, Any, Optional, List
from botocore.exceptions import ClientError, BotoCoreError
import logging

logger = logging.getLogger(__name__)


class AWSIntegration:
    """
    Integration class for AWS services (Secrets Manager, SSM Parameter Store, ECR, IAM, etc.)

    Supports multi-tenant access via AWS STS AssumeRole for cross-account operations.

    ==================================================================================
    AUTHENTICATION TYPES - Stored in infra_vendor_accounts_mst.auth_config (JSONB)
    ==================================================================================

    The system supports 2 main authentication types, determined by the
    "authentication_type" field in auth_config:

    ---------------------------------------------------------------------------------
    1. IAM ROLE AUTHENTICATION (Recommended for Production)
    ---------------------------------------------------------------------------------
    Uses the IAM role attached to the EC2 instance or ECS task where the app runs.
    No credentials need to be stored in the database - AWS SDK finds them automatically.

    Use Case:
    - Production deployments on EC2, ECS, Lambda
    - When your infrastructure supports IAM roles
    - Most secure option (no credential storage)

    Database Example:
    {
        "authentication_type": "iam_role",
        "region": "us-east-1"
    }

    How it works:
    - boto3.Session(region_name=region) with NO credentials
    - AWS SDK automatically uses the instance/task IAM role
    - Credentials are rotated automatically by AWS

    ---------------------------------------------------------------------------------
    2. ACCESS KEY AUTHENTICATION (Use for Local Development Only)
    ---------------------------------------------------------------------------------
    Uses explicit AWS access keys stored in the database.
    NOT recommended for production due to security risks.

    Use Case:
    - Local development on developer machines
    - CI/CD pipelines that don't support IAM roles
    - Testing environments

    Database Example:
    {
        "authentication_type": "access_key",
        "aws_access_key_id": "AKIAIOSFODNN7EXAMPLE",
        "aws_secret_access_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        "region": "us-east-1"
    }

    How it works:
    - boto3.Session(aws_access_key_id=..., aws_secret_access_key=..., region_name=...)
    - Uses explicit credentials from database
    - Credentials must be manually rotated

    Security Warning:
    - Never commit access keys to git
    - Use IAM users with minimal permissions
    - Rotate keys regularly
    - Consider encrypting auth_config in production

    ---------------------------------------------------------------------------------
    ADVANCED: CROSS-ACCOUNT ACCESS via AssumeRole (Optional)
    ---------------------------------------------------------------------------------
    Both authentication types above can be combined with AssumeRole for cross-account
    or cross-tenant access. This is useful for multi-tenant SaaS applications.

    Use Case:
    - Managing resources in customer AWS accounts
    - Accessing resources across multiple AWS accounts
    - Tenant isolation in multi-tenant architectures

    Example 1: IAM Role + AssumeRole (Production Multi-Tenant)
    {
        "authentication_type": "iam_role",
        "region": "us-west-2",
        "assume_role_arn": "arn:aws:iam::123456789012:role/CustomerAccessRole",
        "external_id": "unique-security-token",          // Recommended for security
        "session_duration": 3600,                        // Session duration in seconds
        "session_name": "ObsToolSession"                 // Session name for CloudTrail
    }

    Example 2: Access Key + AssumeRole (Dev/Testing Multi-Tenant)
    {
        "authentication_type": "access_key",
        "aws_access_key_id": "AKIA...",
        "aws_secret_access_key": "wJalr...",
        "region": "us-east-1",
        "assume_role_arn": "arn:aws:iam::987654321098:role/TenantAccessRole",
        "external_id": "tenant-specific-id"
    }

    How it works:
    1. First authenticate using base credentials (IAM role or access keys)
    2. Call STS AssumeRole to get temporary credentials for target account
    3. Use temporary credentials to access resources in target account
    4. Temporary credentials auto-expire after session_duration

    ---------------------------------------------------------------------------------
    FIELD REFERENCE
    ---------------------------------------------------------------------------------
    Required Fields:
    - authentication_type: "iam_role" | "access_key" (defaults to "iam_role")
    - region: AWS region (e.g., "us-east-1", "us-west-2")

    Required for "access_key" type:
    - aws_access_key_id: AWS access key ID
    - aws_secret_access_key: AWS secret access key

    Optional (for AssumeRole):
    - assume_role_arn: ARN of role to assume in target account
    - external_id: Security token for AssumeRole (recommended)
    - session_duration: Session duration in seconds (default: 3600, max: 43200)
    - session_name: Session name for CloudTrail auditing (default: "ObsToolSession")

    ==================================================================================
    """

    # AWS service clients cache to avoid recreating clients
    _clients_cache: Dict[str, Any] = {}

    @staticmethod
    def _get_base_session(auth_config: Dict[str, str]) -> boto3.Session:
        """
        Create base boto3 session from auth config.

        Args:
            auth_config: Authentication configuration dict

        Returns:
            boto3.Session configured with base credentials

        Raises:
            ValueError: If authentication configuration is invalid
        """
        auth_type = auth_config.get("authentication_type", "iam_role")
        region = auth_config.get("region", "us-east-1")

        if auth_type == "access_key":
            # Use explicit access keys (not recommended for production)
            access_key = auth_config.get("aws_access_key_id")
            secret_key = auth_config.get("aws_secret_access_key")

            if not access_key or not secret_key:
                raise ValueError("aws_access_key_id and aws_secret_access_key are required for access_key authentication")

            return boto3.Session(
                aws_access_key_id=access_key,
                aws_secret_access_key=secret_key,
                region_name=region
            )
        elif auth_type == "iam_role":
            # Use EC2 instance IAM role (recommended)
            return boto3.Session(region_name=region)
        else:
            raise ValueError(f"Unsupported authentication_type: {auth_type}. Use 'iam_role' or 'access_key'")

    @staticmethod
    def _assume_role(base_session: boto3.Session, auth_config: Dict[str, str]) -> boto3.Session:
        """
        Assume a role for cross-account or cross-tenant access.

        Args:
            base_session: Base boto3 session with initial credentials
            auth_config: Auth configuration containing assume_role_arn

        Returns:
            boto3.Session with assumed role credentials

        Raises:
            ValueError: If assume_role_arn is missing
            Exception: If AssumeRole operation fails
        """
        role_arn = auth_config.get("assume_role_arn")
        if not role_arn:
            raise ValueError("assume_role_arn is required for AssumeRole operation")

        # Get STS client from base session
        sts_client = base_session.client("sts")

        # Prepare AssumeRole parameters
        assume_role_params = {
            "RoleArn": role_arn,
            "RoleSessionName": auth_config.get("session_name", "ObsToolSession"),
            "DurationSeconds": int(auth_config.get("session_duration", 3600))
        }

        # Add external ID if provided (security best practice)
        if "external_id" in auth_config:
            assume_role_params["ExternalId"] = auth_config["external_id"]

        try:
            # Assume the role
            response = sts_client.assume_role(**assume_role_params)
            credentials = response["Credentials"]

            # Create new session with assumed role credentials
            return boto3.Session(
                aws_access_key_id=credentials["AccessKeyId"],
                aws_secret_access_key=credentials["SecretAccessKey"],
                aws_session_token=credentials["SessionToken"],
                region_name=auth_config.get("region", "us-east-1")
            )
        except ClientError as e:
            logger.error(f"Failed to assume role {role_arn}: {str(e)}")
            raise Exception(f"AssumeRole failed: {str(e)}")

    @staticmethod
    def get_client(auth_config: Dict[str, str], service_name: str, use_assume_role: bool = True):
        """
        Get AWS service client with proper authentication and optional AssumeRole.

        Args:
            auth_config: Authentication configuration dict
            service_name: AWS service name (e.g., 'secretsmanager', 'ssm', 's3')
            use_assume_role: Whether to use AssumeRole if assume_role_arn is present

        Returns:
            boto3 client for the specified service

        Example:
            client = AWSIntegration.get_client(auth_config, 'secretsmanager')
        """
        # Create base session
        base_session = AWSIntegration._get_base_session(auth_config)

        # Check if we need to assume a role
        if use_assume_role and "assume_role_arn" in auth_config:
            session = AWSIntegration._assume_role(base_session, auth_config)
        else:
            session = base_session

        # Create and return the client
        return session.client(service_name)

    # ==================== SECRETS MANAGER OPERATIONS ====================

    @staticmethod
    def get_secret(auth_config: Dict[str, str], secret_name: str) -> Dict[str, Any]:
        """
        Retrieve a specific secret by name from AWS Secrets Manager.

        Args:
            auth_config: Authentication configuration dict
            secret_name: Exact name or ARN of the secret (e.g., "prod/database/password")

        Returns:
            Dict containing secret data:
            {
                "name": str,
                "value": str or dict,  # String or JSON-parsed dict
                "arn": str,
                "version_id": str,
                "created_date": datetime,
                "last_updated_date": datetime
            }

        Raises:
            Exception: If secret retrieval fails

        Example:
            secret = AWSIntegration.get_secret(auth_config, "prod/api/key")
            api_key = secret["value"]
        """
        try:
            client = AWSIntegration.get_client(auth_config, "secretsmanager")
            response = client.get_secret_value(SecretId=secret_name)

            # Parse secret value (could be string or JSON)
            secret_value = response.get("SecretString")
            try:
                # Try to parse as JSON
                parsed_value = json.loads(secret_value)
            except (json.JSONDecodeError, TypeError):
                # If not JSON, use as-is
                parsed_value = secret_value

            return {
                "name": response.get("Name"),
                "value": parsed_value,
                "arn": response.get("ARN"),
                "version_id": response.get("VersionId"),
                "created_date": response.get("CreatedDate"),
                "last_updated_date": response.get("LastChangedDate", response.get("CreatedDate"))
            }
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            if error_code == "ResourceNotFoundException":
                raise Exception(f"Secret not found: {secret_name}")
            elif error_code == "AccessDeniedException":
                raise Exception(f"Access denied to secret: {secret_name}")
            else:
                logger.error(f"Failed to get secret {secret_name}: {str(e)}")
                raise Exception(f"Failed to retrieve secret: {str(e)}")

    @staticmethod
    def create_secret(
        auth_config: Dict[str, str],
        secret_name: str,
        secret_value: Any,
        description: Optional[str] = None,
        tags: Optional[List[Dict[str, str]]] = None
    ) -> Dict[str, Any]:
        """
        Create a new secret in AWS Secrets Manager.

        Args:
            auth_config: Authentication configuration dict
            secret_name: Name for the new secret (e.g., "prod/database/password")
            secret_value: Secret value (string or dict - will be JSON-serialized)
            description: Optional description
            tags: Optional list of tags [{"Key": "Environment", "Value": "prod"}]

        Returns:
            Dict containing:
            {
                "arn": str,
                "name": str,
                "version_id": str
            }

        Raises:
            Exception: If secret creation fails

        Example:
            result = AWSIntegration.create_secret(
                auth_config,
                "prod/api/key",
                {"api_key": "secret123", "api_secret": "secret456"},
                description="Production API credentials"
            )
        """
        try:
            client = AWSIntegration.get_client(auth_config, "secretsmanager")

            # Prepare secret string
            if isinstance(secret_value, dict):
                secret_string = json.dumps(secret_value)
            else:
                secret_string = str(secret_value)

            params = {
                "Name": secret_name,
                "SecretString": secret_string
            }

            if description:
                params["Description"] = description
            if tags:
                params["Tags"] = tags

            response = client.create_secret(**params)

            return {
                "arn": response.get("ARN"),
                "name": response.get("Name"),
                "version_id": response.get("VersionId")
            }
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            error_message = str(e)

            if error_code == "ResourceExistsException":
                raise Exception(f"Secret already exists: {secret_name}")
            elif error_code == "InvalidRequestException" and "scheduled for deletion" in error_message:
                raise Exception(
                    f"Secret '{secret_name}' is scheduled for deletion. "
                    f"To create a new secret with this name, you must either:\n"
                    f"1. Wait for the scheduled deletion to complete (7-30 days)\n"
                    f"2. Restore and force-delete manually using AWS CLI:\n"
                    f"   aws secretsmanager restore-secret --secret-id {secret_name}\n"
                    f"   aws secretsmanager delete-secret --secret-id {secret_name} --force-delete-without-recovery"
                )
            else:
                logger.error(f"Failed to create secret {secret_name}: {error_message}")
                raise Exception(f"Failed to create secret: {error_message}")

    @staticmethod
    def update_secret(
        auth_config: Dict[str, str],
        secret_name: str,
        secret_value: Any,
        description: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Update an existing secret in AWS Secrets Manager.

        Args:
            auth_config: Authentication configuration dict
            secret_name: Name or ARN of the secret to update
            secret_value: New secret value (string or dict)
            description: Optional updated description

        Returns:
            Dict containing:
            {
                "arn": str,
                "name": str,
                "version_id": str
            }

        Example:
            result = AWSIntegration.update_secret(
                auth_config,
                "prod/api/key",
                {"api_key": "newsecret123", "api_secret": "newsecret456"}
            )
        """
        try:
            client = AWSIntegration.get_client(auth_config, "secretsmanager")

            # Prepare secret string
            if isinstance(secret_value, dict):
                secret_string = json.dumps(secret_value)
            else:
                secret_string = str(secret_value)

            params = {
                "SecretId": secret_name,
                "SecretString": secret_string
            }

            if description:
                params["Description"] = description

            response = client.update_secret(**params)

            return {
                "arn": response.get("ARN"),
                "name": response.get("Name"),
                "version_id": response.get("VersionId")
            }
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            error_message = str(e)

            if error_code == "ResourceNotFoundException":
                raise Exception(f"Secret not found: {secret_name}")
            elif error_code == "InvalidRequestException" and "scheduled for deletion" in error_message:
                raise Exception(
                    f"Secret '{secret_name}' is scheduled for deletion and cannot be updated. "
                    f"To update this secret, you must first restore it:\n"
                    f"   aws secretsmanager restore-secret --secret-id {secret_name}"
                )
            else:
                logger.error(f"Failed to update secret {secret_name}: {error_message}")
                raise Exception(f"Failed to update secret: {error_message}")

    # ==================== SSM PARAMETER STORE OPERATIONS ====================

    @staticmethod
    def get_parameter(
        auth_config: Dict[str, str],
        parameter_name: str,
        with_decryption: bool = True
    ) -> Dict[str, Any]:
        """
        Retrieve a specific parameter by name from AWS Systems Manager Parameter Store.

        Args:
            auth_config: Authentication configuration dict
            parameter_name: Exact name of the parameter (e.g., "/app/prod/database/host")
            with_decryption: Whether to decrypt SecureString parameters

        Returns:
            Dict containing:
            {
                "name": str,
                "value": str,
                "type": str,  # "String", "StringList", or "SecureString"
                "version": int,
                "last_modified_date": datetime,
                "arn": str
            }

        Example:
            param = AWSIntegration.get_parameter(auth_config, "/app/prod/database/host")
            db_host = param["value"]
        """
        try:
            client = AWSIntegration.get_client(auth_config, "ssm")

            response = client.get_parameter(
                Name=parameter_name,
                WithDecryption=with_decryption
            )

            param = response.get("Parameter", {})
            return {
                "name": param.get("Name"),
                "value": param.get("Value"),
                "type": param.get("Type"),
                "version": param.get("Version"),
                "last_modified_date": param.get("LastModifiedDate"),
                "arn": param.get("ARN")
            }
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            if error_code == "ParameterNotFound":
                raise Exception(f"Parameter not found: {parameter_name}")
            else:
                logger.error(f"Failed to get parameter {parameter_name}: {str(e)}")
                raise Exception(f"Failed to retrieve parameter: {str(e)}")

    @staticmethod
    def get_parameters_by_path(
        auth_config: Dict[str, str],
        path: str,
        recursive: bool = True,
        with_decryption: bool = True
    ) -> List[Dict[str, Any]]:
        """
        Retrieve all parameters under a specific path from SSM Parameter Store.

        Args:
            auth_config: Authentication configuration dict
            path: Parameter path prefix (e.g., "/app/prod/")
            recursive: Whether to retrieve all parameters under the path hierarchy
            with_decryption: Whether to decrypt SecureString parameters

        Returns:
            List of parameter dicts:
            [{
                "name": str,
                "value": str,
                "type": str,
                "version": int,
                "last_modified_date": datetime,
                "arn": str
            }]

        Example:
            # Get all parameters under /app/prod/
            params = AWSIntegration.get_parameters_by_path(auth_config, "/app/prod/")
            for param in params:
                print(f"{param['name']}: {param['value']}")
        """
        try:
            client = AWSIntegration.get_client(auth_config, "ssm")

            params = {
                "Path": path,
                "Recursive": recursive,
                "WithDecryption": with_decryption
            }

            # Handle pagination
            parameters = []
            next_token = None

            while True:
                if next_token:
                    params["NextToken"] = next_token

                response = client.get_parameters_by_path(**params)

                for param in response.get("Parameters", []):
                    parameters.append({
                        "name": param.get("Name"),
                        "value": param.get("Value"),
                        "type": param.get("Type"),
                        "version": param.get("Version"),
                        "last_modified_date": param.get("LastModifiedDate"),
                        "arn": param.get("ARN")
                    })

                next_token = response.get("NextToken")
                if not next_token:
                    break

            return parameters
        except ClientError as e:
            logger.error(f"Failed to get parameters by path {path}: {str(e)}")
            raise Exception(f"Failed to retrieve parameters: {str(e)}")

    @staticmethod
    def put_parameter(
        auth_config: Dict[str, str],
        parameter_name: str,
        parameter_value: str,
        parameter_type: str = "String",
        description: Optional[str] = None,
        overwrite: bool = False,
        tags: Optional[List[Dict[str, str]]] = None
    ) -> Dict[str, Any]:
        """
        Create or update a parameter in SSM Parameter Store.

        Args:
            auth_config: Authentication configuration dict
            parameter_name: Name of the parameter (e.g., "/app/prod/database/host")
            parameter_value: Value of the parameter
            parameter_type: Type ("String", "StringList", or "SecureString")
            description: Optional description
            overwrite: Whether to overwrite existing parameter
            tags: Optional list of tags [{"Key": "Environment", "Value": "prod"}]

        Returns:
            Dict containing:
            {
                "version": int,

                "tier": str,
                "arn": str,
                "name": str,
                "type": str
            }

        Example:
            result = AWSIntegration.put_parameter(
                auth_config,
                "/app/prod/database/host",
                "db.example.com",
                parameter_type="String",
                overwrite=True
            )
        """
        try:
            client = AWSIntegration.get_client(auth_config, "ssm")

            params = {
                "Name": parameter_name,
                "Value": parameter_value,
                "Type": parameter_type
            }

            # AWS API restriction: tags and overwrite cannot be used together
            # When tags are provided, omit overwrite (used for creation only)
            # When tags are not provided, include overwrite (used for updates)
            if tags:
                params["Tags"] = tags
            else:
                params["Overwrite"] = overwrite

            if description:
                params["Description"] = description

            response = client.put_parameter(**params)

            # Fetch the parameter to get the ARN
            param_info = AWSIntegration.get_parameter(auth_config, parameter_name, with_decryption=False)

            return {
                "version": response.get("Version"),
                "tier": response.get("Tier", "Standard"),
                "arn": param_info.get("arn"),
                "name": param_info.get("name"),
                "type": param_info.get("type")
            }
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            if error_code == "ParameterAlreadyExists":
                raise Exception(f"Parameter already exists: {parameter_name}. Use overwrite=True to update.")
            else:
                logger.error(f"Failed to put parameter {parameter_name}: {str(e)}")
                raise Exception(f"Failed to put parameter: {str(e)}")

    # ========================================================================
    # ECR (Elastic Container Registry) Operations
    # ========================================================================

    @staticmethod
    def create_ecr_repository(
        auth_config: Dict[str, Any],
        repository_name: str,
        tags: Optional[List[Dict[str, str]]] = None
    ) -> Dict[str, Any]:
        """
        Create an ECR repository for container images.

        Args:
            auth_config: AWS authentication configuration
            repository_name: Name of the ECR repository (e.g., 'acme_us-east-1_prod_payment-api')
            tags: Optional list of tags [{"Key": "Name", "Value": "val"}]

        Returns:
            Dict containing:
                - repository_uri: URI for pushing/pulling images
                - repository_arn: ARN of the repository
                - registry_id: AWS account ID
                - repository_name: Name of the repository

        Raises:
            Exception: If repository creation fails
        """
        try:
            ecr_client = AWSIntegration.get_client(auth_config, "ecr")

            # Prepare create repository params
            create_params = {
                "repositoryName": repository_name,
                "imageScanningConfiguration": {"scanOnPush": True},  # Enable vulnerability scanning
                "imageTagMutability": "MUTABLE",  # Allow tag updates
            }

            if tags:
                create_params["tags"] = tags

            # Create repository
            response = ecr_client.create_repository(**create_params)
            repository = response["repository"]

            logger.info(f"Created ECR repository: {repository_name}")

            # Set lifecycle policy to keep last 10 images
            lifecycle_policy = {
                "rules": [
                    {
                        "rulePriority": 1,
                        "description": "Keep last 10 images",
                        "selection": {
                            "tagStatus": "any",
                            "countType": "imageCountMoreThan",
                            "countNumber": 10
                        },
                        "action": {"type": "expire"}
                    }
                ]
            }

            ecr_client.put_lifecycle_policy(
                repositoryName=repository_name,
                lifecyclePolicyText=json.dumps(lifecycle_policy)
            )

            return {
                "repository_uri": repository["repositoryUri"],
                "repository_arn": repository["repositoryArn"],
                "registry_id": repository["registryId"],
                "repository_name": repository["repositoryName"],
                "created_at": repository.get("createdAt")
            }

        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code")
            if error_code == "RepositoryAlreadyExistsException":
                # Repository already exists - fetch and return its details
                logger.info(f"ECR repository already exists: {repository_name}")
                try:
                    response = ecr_client.describe_repositories(
                        repositoryNames=[repository_name]
                    )
                    repository = response["repositories"][0]
                    return {
                        "repository_uri": repository["repositoryUri"],
                        "repository_arn": repository["repositoryArn"],
                        "registry_id": repository["registryId"],
                        "repository_name": repository["repositoryName"],
                        "created_at": repository.get("createdAt")
                    }
                except ClientError as desc_error:
                    logger.error(f"Failed to describe existing repository: {str(desc_error)}")
                    raise Exception(f"Repository exists but failed to fetch details: {str(desc_error)}")
            else:
                logger.error(f"Failed to create ECR repository {repository_name}: {str(e)}")
                raise Exception(f"Failed to create ECR repository: {str(e)}")

    # ========================================================================
    # IAM Role Operations for GitHub OIDC
    # ========================================================================

    @staticmethod
    def ensure_github_oidc_provider(auth_config: Dict[str, Any]) -> str:
        """
        Ensure GitHub OIDC provider exists in AWS account.
        Creates it if it doesn't exist.

        Args:
            auth_config: AWS authentication configuration

        Returns:
            Provider ARN

        Raises:
            Exception: If provider check/creation fails
        """
        try:
            iam_client = AWSIntegration.get_client(auth_config, "iam")
            sts_client = AWSIntegration.get_client(auth_config, "sts")

            # Get AWS account ID
            account_id = sts_client.get_caller_identity()["Account"]
            provider_url = "token.actions.githubusercontent.com"
            provider_arn = f"arn:aws:iam::{account_id}:oidc-provider/{provider_url}"

            # Check if provider exists
            try:
                iam_client.get_open_id_connect_provider(
                    OpenIDConnectProviderArn=provider_arn
                )
                logger.info(f"GitHub OIDC provider already exists: {provider_arn}")
                return provider_arn
            except ClientError as e:
                if e.response.get("Error", {}).get("Code") == "NoSuchEntity":
                    # Provider doesn't exist, create it
                    logger.info("Creating GitHub OIDC provider...")
                    response = iam_client.create_open_id_connect_provider(
                        Url=f"https://{provider_url}",
                        ClientIDList=["sts.amazonaws.com"],
                        ThumbprintList=["6938fd4d98bab03faadb97b34396831e3780aea1"]  # GitHub's thumbprint
                    )
                    logger.info(f"Created GitHub OIDC provider: {response['OpenIDConnectProviderArn']}")
                    return response["OpenIDConnectProviderArn"]
                else:
                    raise

        except ClientError as e:
            logger.error(f"Failed to ensure GitHub OIDC provider: {str(e)}")
            raise Exception(f"Failed to ensure GitHub OIDC provider: {str(e)}")

    @staticmethod
    def create_github_oidc_role(
        auth_config: Dict[str, Any],
        role_name: str,
        github_repo: str,
        branch_name: str,
        ecr_repo_arn: str
    ) -> Dict[str, Any]:
        """
        Create IAM role for GitHub Actions with OIDC authentication.

        Args:
            auth_config: AWS authentication configuration
            role_name: Name for the IAM role (e.g., 'GitHubActions_payment_api_company-payment-service_prod')
            github_repo: GitHub repository in format 'org/repo'
            branch_name: Git branch name
            ecr_repo_arn: ARN of the ECR repository

        Returns:
            Dict containing:
                - role_arn: ARN of the created role
                - role_name: Name of the role
                - trust_policy: Trust policy document

        Raises:
            Exception: If role creation fails
        """
        try:
            iam_client = AWSIntegration.get_client(auth_config, "iam")
            sts_client = AWSIntegration.get_client(auth_config, "sts")

            # Get AWS account ID and OIDC provider ARN
            account_id = sts_client.get_caller_identity()["Account"]
            oidc_provider_arn = AWSIntegration.ensure_github_oidc_provider(auth_config)
            oidc_provider = oidc_provider_arn.split("/")[-1]

            # Build trust policy for GitHub OIDC
            trust_policy = {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": {
                            "Federated": oidc_provider_arn
                        },
                        "Action": "sts:AssumeRoleWithWebIdentity",
                        "Condition": {
                            "StringEquals": {
                                f"{oidc_provider}:aud": "sts.amazonaws.com"
                            },
                            "StringLike": {
                                f"{oidc_provider}:sub": f"repo:{github_repo}:ref:refs/heads/{branch_name}"
                            }
                        }
                    }
                ]
            }

            # Create IAM role
            try:
                response = iam_client.create_role(
                    RoleName=role_name,
                    AssumeRolePolicyDocument=json.dumps(trust_policy),
                    Description=f"GitHub Actions deployment role for {github_repo}",
                    Tags=[
                        {"Key": "ManagedBy", "Value": "ObsTool"},
                        {"Key": "GitHubRepo", "Value": github_repo},
                        {"Key": "Branch", "Value": branch_name}
                    ]
                )
                role_arn = response["Role"]["Arn"]
                logger.info(f"Created IAM role: {role_name}")
            except ClientError as e:
                if e.response.get("Error", {}).get("Code") == "EntityAlreadyExists":
                    # Role already exists, get its ARN
                    logger.info(f"IAM role already exists: {role_name}")
                    response = iam_client.get_role(RoleName=role_name)
                    role_arn = response["Role"]["Arn"]
                else:
                    raise

            # Attach ECR PowerUser managed policy
            try:
                iam_client.attach_role_policy(
                    RoleName=role_name,
                    PolicyArn="arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryPowerUser"
                )
                logger.info("Attached AmazonEC2ContainerRegistryPowerUser policy")
            except ClientError as e:
                if e.response.get("Error", {}).get("Code") != "PolicyAlreadyAttached":
                    logger.warning(f"Failed to attach ECR policy: {str(e)}")

            # Create and attach custom inline policy for ECS/EC2/Logs/SSM
            inline_policy = {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Action": [
                            "ecs:UpdateService",
                            "ecs:DescribeServices",
                            "ecs:RegisterTaskDefinition",
                            "ecs:DescribeTaskDefinition",
                            "ecs:ListTasks",
                            "ecs:DescribeTasks",
                            "ecs:CreateService"
                        ],
                        "Resource": "*"
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "ec2:DescribeInstances",
                            "ec2:DescribeSecurityGroups",
                            "ec2:DescribeSubnets",
                            "ec2:DescribeVpcs"
                        ],
                        "Resource": "*"
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "logs:CreateLogGroup",
                            "logs:CreateLogStream",
                            "logs:PutLogEvents",
                            "logs:DescribeLogStreams"
                        ],
                        "Resource": "*"
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "ssm:SendCommand"
                        ],
                        "Resource": [
                            f"arn:aws:ec2:*:{account_id}:instance/*",
                            "arn:aws:ssm:*::document/AWS-RunShellScript"
                        ]
                    },
                    {
                        "Effect": "Allow",
                        "Action": [
                            "ssm:GetCommandInvocation",
                            "ssm:ListCommandInvocations",
                            "ssm:ListCommands",
                            "ssm:DescribeInstanceInformation"
                        ],
                        "Resource": "*"
                    },
                    {
                        "Effect": "Allow",
                        "Action": "iam:PassRole",
                        "Resource": "*",
                        "Condition": {
                            "StringLike": {
                                "iam:PassedToService": "ecs-tasks.amazonaws.com"
                            }
                        }
                    }
                ]
            }

            try:
                iam_client.put_role_policy(
                    RoleName=role_name,
                    PolicyName="GitHubActionsDeploymentPolicy",
                    PolicyDocument=json.dumps(inline_policy)
                )
                logger.info("Attached custom deployment policy")
            except ClientError as e:
                logger.warning(f"Failed to attach custom policy: {str(e)}")

            return {
                "role_arn": role_arn,
                "role_name": role_name,
                "trust_policy": trust_policy
            }

        except ClientError as e:
            logger.error(f"Failed to create GitHub OIDC role {role_name}: {str(e)}")
            raise Exception(f"Failed to create IAM role: {str(e)}")
