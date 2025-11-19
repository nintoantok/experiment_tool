"""
Pipeline Management Service

Service layer for managing CI/CD pipelines including:
- Pipeline creation with AWS resource provisioning (ECR, IAM roles)
- GitHub Actions YAML generation from templates
- Hierarchical pipeline vendor configuration lookup
"""

import os
from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import HTTPException
import logging

from app.core.enum import InfraVendorEnum, PipelineAgentEnum, PipelineRunStatusEnum
from app.schemas.pipeline_schemas import CreatePipelineRequest, CreatePipelineResponse
from app.repository.pipeline_mst_repository import PipelineMstRepository
from app.repository.pipeline_vendor_mst_repository import PipelineVendorMstRepository
from app.repository.services_mst_repository import ServicesMstRepository
from app.repository.language_ref_repository import LanguageRefRepository
from app.repository.infra_vendor_accounts_mst_repository import InfraVendorAccountsMstRepository
from app.repository.infrastructure_mst_repository import InfrastructureMstRepository
from app.integrations.aws_integration import AWSIntegration
from app.domain.validators.pipeline_rules import PipelineValidator
from app.services.ecs_deployment_service import EcsDeploymentService
from app.services.ec2_deployment_service import Ec2DeploymentService
from app.repository.aws_secrets_parameters_mst_repository import AWSSecretsParametersMstRepository

# Import utilities
from app.utils.pipeline_helpers import (
    sanitize_name,
    generate_pipeline_code,
    generate_workflow_filename,
    generate_commit_message,
    generate_iam_role_name,
    parse_repo_url,
    generate_run_code
)
from app.utils.github_status_mapper import map_github_status
from app.tasks.pipeline_polling import start_pipeline_polling

logger = logging.getLogger(__name__)


class PipelineMgmtService:
    """
    Pipeline management service for creating and managing CI/CD pipelines.
    Currently supports GitHub Actions with AWS infrastructure.
    """

    def __init__(self, db: AsyncSession):
        self.db = db
        self.pipeline_repo = PipelineMstRepository(db)
        self.pipeline_vendor_repo = PipelineVendorMstRepository(db)
        self.service_repo = ServicesMstRepository(db)
        self.language_repo = LanguageRefRepository(db)
        self.infra_vendor_accounts_repo = InfraVendorAccountsMstRepository(db)
        self.infrastructure_repo = InfrastructureMstRepository(db)
        self.secrets_params_repo = AWSSecretsParametersMstRepository(db)

    async def create_pipeline(self, data: CreatePipelineRequest) -> CreatePipelineResponse:
        """
        Create a new CI/CD pipeline with AWS resources and YAML generation.

        Steps:
        1. Validate input and check for duplicates
        2. Get service details and validate infrastructure
        3. Validate language reference
        4. Lookup pipeline vendor configuration (hierarchical)
        5. Get AWS authentication config
        6. Create ECR repository
        7. Create GitHub OIDC IAM role
        8. Generate YAML from template
        9. Save pipeline configuration

        Args:
            data: CreatePipelineRequest with pipeline configuration

        Returns:
            CreatePipelineResponse with pipeline details and generated YAML

        Raises:
            HTTPException: For various error conditions (400, 404, 500)
        """
        try:
            # Step 1: Validate input
            logger.info(f"Creating pipeline for service: {data.service_code}")
            PipelineValidator.validate_create_pipeline_request(data)

            # Step 2: Check for duplicate pipeline
            existing = await self.pipeline_repo.check_pipeline_exists(
                service_code=data.service_code,
                repo_url=data.github_repository,
                branch=data.branch_name,
                folder=data.folder,
                language_code=data.language_code,
                environment=data.environment.value
            )

            if existing:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Pipeline already exists for this configuration. "
                        f"Existing pipeline code: {existing.code}"
                    )
                )

            # Step 3: Get service details
            service = await self.service_repo.get_by_code(data.service_code)
            if not service:
                raise HTTPException(
                    status_code=404,
                    detail=f"Service not found: {data.service_code}"
                )

            # Validate infrastructure vendor
            if service.infra_vendor_enum != InfraVendorEnum.aws:
                raise HTTPException(
                    status_code=400,
                    detail=f"Only AWS infrastructure is currently supported. Service uses: {service.infra_vendor_enum.value}"
                )

            # Step 4: Validate language reference
            language_ref = await self.language_repo.get_by_code(data.language_code)
            if not language_ref:
                raise HTTPException(
                    status_code=404,
                    detail=f"Language not found: {data.language_code}"
                )

            # Step 5: Hierarchical pipeline vendor lookup
            pipeline_vendor = await self.pipeline_vendor_repo.get_by_service_hierarchy(
                service_code=data.service_code,
                resource_group_code=service.resource_group_mst_code,
                application_code=service.applications_mst_code,
                tenant_code=service.tenants_mst_code,
                environment=data.environment.value
            )

            if not pipeline_vendor:
                raise HTTPException(
                    status_code=404,
                    detail=(
                        f"No pipeline vendor configuration found for service '{data.service_code}' "
                        f"in environment '{data.environment.value}'. "
                        "Please configure pipeline vendor at service, resource group, application, or tenant level."
                    )
                )

            if pipeline_vendor.pipeline_agent_enum != PipelineAgentEnum.github_actions:
                raise HTTPException(
                    status_code=400,
                    detail=f"Pipeline vendor must be GitHub Actions. Found: {pipeline_vendor.pipeline_agent_enum.value}"
                )

            # Extract GitHub PAT from pipeline vendor config
            github_pat = pipeline_vendor.auth_config.get("github_pat") if pipeline_vendor.auth_config else None
            if not github_pat:
                raise HTTPException(
                    status_code=500,
                    detail="GitHub PAT not configured in pipeline vendor. Please update pipeline_vendor_mst.auth_config"
                )

            # Step 6: Get AWS authentication config
            aws_auth_config = await self._get_aws_auth_config(service, data.environment.value)

            # Step 7: Create ECR repository
            logger.info(f"Creating ECR repository for service: {data.service_code}")
            ecr_repo_name = self._build_ecr_repo_name(
                tenant_name=service.tenant.name,
                region=service.region_display,
                environment=data.environment.value,
                service_name=service.name
            )

            ecr_result = AWSIntegration.create_ecr_repository(
                auth_config=aws_auth_config,
                repository_name=ecr_repo_name,
                tags=[
                    {"Key": "Service", "Value": service.code},
                    {"Key": "Environment", "Value": data.environment.value},
                    {"Key": "ManagedBy", "Value": "ObsTool"}
                ]
            )
            ecr_uri = ecr_result["repository_uri"]
            ecr_arn = ecr_result["repository_arn"]
            logger.info(f"ECR repository created/found: {ecr_uri}")

            # Step 8: Ensure GitHub OIDC provider exists
            logger.info("Ensuring GitHub OIDC provider exists")
            AWSIntegration.ensure_github_oidc_provider(aws_auth_config)

            # Step 9: Create GitHub OIDC IAM role
            logger.info(f"Creating IAM role for GitHub Actions")
            iam_role_name = generate_iam_role_name(
                service_code=service.code,
                environment=data.environment.value,
                branch_name=data.branch_name
            )
            logger.info(f"Generated IAM role name: {iam_role_name} (length: {len(iam_role_name)})")

            iam_result = AWSIntegration.create_github_oidc_role(
                auth_config=aws_auth_config,
                role_name=iam_role_name,
                github_repo=data.github_repository,
                branch_name=data.branch_name,
                ecr_repo_arn=ecr_arn
            )
            iam_role_arn = iam_result["role_arn"]
            logger.info(f"IAM role created/found: {iam_role_arn}")

            # Step 10: Fetch secrets/parameters for auto-injection
            logger.info(f"Fetching secrets and parameters for service: {service.code}")
            secrets_params = await self._get_service_secrets_and_params(
                service_code=service.code,
                environment=data.environment
            )
            logger.info(f"Found {len(secrets_params)} secrets/parameters to auto-inject")

            # Step 10.1: Get infrastructure config for deployment (using hierarchical lookup)
            # Use the same infrastructure record from auth config lookup
            from app.core.enum import EnvironmentEnum
            env_enum = EnvironmentEnum(data.environment.value)

            infrastructure = await self.infrastructure_repo.get_by_service_hierarchy(
                service_code=service.code,
                resource_group_code=service.resource_group_mst_code,
                application_code=service.applications_mst_code,
                tenant_code=service.tenants_mst_code,
                environment=env_enum,
                infrastructuretype_ref_code=service.infrastructuretype_ref_code
            )

            if not infrastructure:
                raise HTTPException(
                    status_code=404,
                    detail=(
                        f"Infrastructure not configured for service '{service.code}' "
                        f"(type: {service.infrastructuretype_ref_code}, environment: '{data.environment.value}'). "
                        "Please configure infrastructure at resource group, application, or tenant level."
                    )
                )

            infrastructure_config = infrastructure.locator if infrastructure.locator else {}

            # Override region in infrastructure_config with service's actual region
            # This ensures ECS/ECR operations use the correct region
            service_region = service.region_ref.region_identifier if service.region_ref else service.region_custom
            if service_region:
                infrastructure_config["region"] = service_region
                logger.info(f"Overriding infrastructure region with service region: {service_region}")

            # Step 10.2: Build deployment config for YAML generation
            # TODO Phase 2: Get AWS account ID dynamically using STS
            account_id = "597189966628"

            # Initialize ECS deployment service for role ARN generation
            ecs_service = EcsDeploymentService()

            deployment_config_for_yaml = {
                "cpu": data.cpu,
                "memory": data.memory,
                "container_port": data.container_port,
                "task_execution_role_arn": ecs_service.get_task_execution_role_arn(account_id),
                "task_role_arn": ecs_service.get_task_role_arn(account_id)
            }

            # Step 10.3: Get AWS region from service's region_ref
            # Use the 'region_identifier' field which contains the actual AWS region (e.g., "us-east-1")
            # instead of the 'code' which has vendor prefix (e.g., "aws-us-east-1")
            aws_region = service.region_ref.region_identifier if service.region_ref else service.region_display
            logger.info(f"Using AWS region: {aws_region}")

            # Step 10.4: Generate YAML from template with deployment steps
            logger.info(f"Generating YAML from template for language: {data.language_code}")
            yaml_content, task_definition_json = await self._generate_yaml_from_template(
                language_ref=language_ref,
                pipeline_agent=pipeline_vendor.pipeline_agent_enum,
                ecr_uri=ecr_uri,
                iam_role_arn=iam_role_arn,
                region=aws_region,
                service=service,
                folder=data.folder,
                branch=data.branch_name,
                environment=data.environment.value,
                deployment_config=deployment_config_for_yaml,
                infrastructure_config=infrastructure_config,
                secrets_params=secrets_params,
                account_id=account_id
            )

            # Step 10.5 & 10.6: Commit both task definition and workflow file in a SINGLE commit
            # This prevents triggering existing workflows twice
            logger.info(f"Committing files to GitHub repository: {data.github_repository}")
            github_commit_result = await self._commit_pipeline_files_batch(
                yaml_content=yaml_content,
                task_definition_json=task_definition_json,
                github_repository=data.github_repository,
                branch_name=data.branch_name,
                service_name=service.name,
                environment=data.environment.value,
                github_pat=github_pat
            )

            # Extract GitHub commit info (may be None if commit failed)
            github_commit_sha = github_commit_result.get("commit_sha") if github_commit_result else None
            workflow_file_path = github_commit_result.get("file_path") if github_commit_result else None
            github_commit_url = github_commit_result.get("commit_url") if github_commit_result else None

            # Step 11: Save pipeline to database
            logger.info(f"Saving pipeline to database")
            pipeline_code = generate_pipeline_code(service.code, data.environment.value)

            # TODO Phase 2: Get AWS account ID dynamically using STS
            # Note: account_id and ecs_service are already defined above in Step 10.2

            # Build deployment_config with AWS resources and user-provided config
            deployment_config = {
                "ecr_repo_url": ecr_uri,
                "iam_role_arn": iam_role_arn,
                "github_commit_sha": github_commit_sha,
                "workflow_file_path": workflow_file_path,
                # Add hardcoded task execution role (Phase 1)
                "task_execution_role_arn": ecs_service.get_task_execution_role_arn(account_id),
                # Add hardcoded task role (Phase 1)
                "task_role_arn": ecs_service.get_task_role_arn(account_id)
            }

            # Add user-provided deployment config (if ECS/EC2)
            if data.cpu:
                deployment_config["cpu"] = data.cpu
            if data.memory:
                deployment_config["memory"] = data.memory
            if data.container_port:
                deployment_config["container_port"] = data.container_port

            # Note: We do NOT store github_pat in pipeline's authentication_config
            # The token is fetched dynamically from pipeline_vendor_mst via hierarchical lookup
            # This ensures single source of truth and easier token rotation
            authentication_config = {}

            pipeline = await self.pipeline_repo.create(
                code=pipeline_code,
                name=data.pipeline_name,
                service_mst_code=data.service_code,
                pipeline_vendor_mst_code=pipeline_vendor.code,
                repo_url=data.github_repository,
                repo_branch=data.branch_name,
                language_ref_code=data.language_code,
                environment=data.environment.value,
                folder=data.folder,
                authentication_config=authentication_config,
                deployment_config=deployment_config
            )

            await self.db.commit()
            logger.info(f"Pipeline created successfully: {pipeline.code}")

            # Step 12: Create initial pipeline run track record for the automatic workflow run
            # This tracks the workflow run that GitHub Actions will automatically trigger
            # when the workflow file is committed (because of on: push trigger)
            initial_run_code = None
            if github_commit_sha:
                from app.repository.pipeline_run_track_repository import PipelineRunTrackRepository
                run_track_repo = PipelineRunTrackRepository(self.db)

                initial_run_code = generate_run_code(pipeline.code)
                logger.info(f"Creating initial pipeline run track record: {initial_run_code}")

                await run_track_repo.create(
                    pipeline_mst_code=pipeline.code,
                    code=initial_run_code,
                    status=PipelineRunStatusEnum.PENDING,
                    commit_sha=github_commit_sha,
                    log_url=None,
                    github_run_id=None,
                    error_message=None
                )

                await self.db.commit()
                logger.info(f"Initial run track record created: {initial_run_code}")

                # Start background polling to track the initial workflow run
                owner, repo = parse_repo_url(data.github_repository)
                start_pipeline_polling(
                    run_code=initial_run_code,
                    pipeline_code=pipeline.code,
                    commit_sha=github_commit_sha,
                    owner=owner,
                    repo=repo,
                    db_session=self.db,
                    github_token=github_pat  # Use the same token from pipeline_vendor
                )
                logger.info(f"Started background polling for initial run: {initial_run_code}")

            # Step 13: Return response
            return CreatePipelineResponse(
                status="success",
                message="Pipeline created successfully",
                pipeline_code=pipeline.code,
                ecr_repo_url=ecr_uri,
                iam_role_arn=iam_role_arn,
                yaml_content=yaml_content,
                github_commit_sha=github_commit_sha,
                workflow_file_path=workflow_file_path,
                github_commit_url=github_commit_url
            )

        except HTTPException:
            # Re-raise HTTP exceptions as-is
            raise
        except ValueError as e:
            # Business logic validation errors
            logger.error(f"Validation error creating pipeline: {str(e)}")
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            # Unexpected errors
            logger.error(f"Unexpected error creating pipeline: {str(e)}", exc_info=True)
            await self.db.rollback()
            raise HTTPException(
                status_code=500,
                detail=f"Failed to create pipeline: {str(e)}"
            )

    # ==================== PRIVATE HELPER METHODS ====================

    async def _get_github_token_for_pipeline(self, pipeline_code: str) -> str:
        """
        Get GitHub token for a pipeline using hierarchical lookup.

        This method:
        1. Fetches the pipeline by code
        2. Gets the associated service
        3. Performs hierarchical pipeline_vendor lookup
        4. Extracts GitHub PAT from pipeline_vendor.auth_config

        Args:
            pipeline_code: Pipeline code

        Returns:
            GitHub Personal Access Token

        Raises:
            HTTPException: If pipeline, service, or token not found
        """
        # Fetch pipeline
        pipeline = await self.pipeline_repo.get_by_code(pipeline_code)
        if not pipeline:
            raise HTTPException(
                status_code=404,
                detail=f"Pipeline with code '{pipeline_code}' not found"
            )

        # Fetch service
        service = await self.service_repo.get_by_code(pipeline.service_mst_code)
        if not service:
            raise HTTPException(
                status_code=404,
                detail=f"Service not found for pipeline: {pipeline_code}"
            )

        # Hierarchical pipeline vendor lookup
        pipeline_vendor = await self.pipeline_vendor_repo.get_by_service_hierarchy(
            service_code=service.code,
            resource_group_code=service.resource_group_mst_code,
            application_code=service.applications_mst_code,
            tenant_code=service.tenants_mst_code,
            environment=pipeline.environment
        )

        if not pipeline_vendor:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"No pipeline vendor configuration found for pipeline '{pipeline_code}' "
                    f"(service: '{service.code}', environment: '{pipeline.environment}'). "
                    "Please configure pipeline vendor at service, resource group, application, or tenant level."
                )
            )

        # Extract GitHub PAT
        github_pat = pipeline_vendor.auth_config.get("github_pat") if pipeline_vendor.auth_config else None
        if not github_pat:
            raise HTTPException(
                status_code=500,
                detail=(
                    f"GitHub PAT not configured in pipeline vendor '{pipeline_vendor.code}'. "
                    "Please update pipeline_vendor_mst.auth_config with 'github_pat' key."
                )
            )

        logger.info(f"Retrieved GitHub token for pipeline '{pipeline_code}' from pipeline_vendor '{pipeline_vendor.code}'")
        return github_pat

    async def _get_aws_auth_config(self, service, environment: str) -> Dict[str, Any]:
        """
        Get AWS authentication configuration using hierarchical lookup.

        Lookup Pattern:
        Hierarchical lookup via InfrastructureMstRepository
        Priority: Resource Group → Application → Tenant
        (Service-level infrastructure is skipped)

        Args:
            service: Service model instance
            environment: Environment string

        Returns:
            AWS auth config dict from infra_vendor_accounts_mst

        Raises:
            HTTPException: If infrastructure or vendor account not configured
        """
        from app.core.enum import EnvironmentEnum

        # Convert environment string to enum
        env_enum = EnvironmentEnum(environment)

        infrastructure = None

        # Hierarchical lookup only (skip service-level check)
        logger.info("Performing hierarchical infrastructure lookup")
        infrastructure = await self.infrastructure_repo.get_by_service_hierarchy(
            service_code=service.code,
            resource_group_code=service.resource_group_mst_code,
            application_code=service.applications_mst_code,
            tenant_code=service.tenants_mst_code,
            environment=env_enum,
            infrastructuretype_ref_code=service.infrastructuretype_ref_code
        )

        # Error if infrastructure not found at any level
        if not infrastructure:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Infrastructure not configured for service '{service.code}' "
                    f"(type: {service.infrastructuretype_ref_code}, environment: '{environment}'). "
                    "Please configure infrastructure at resource group, application, or tenant level."
                )
            )

        # Ensure infrastructure has vendor account
        if not infrastructure.infra_vendor_account:
            raise HTTPException(
                status_code=500,
                detail=(
                    f"Infrastructure '{infrastructure.code}' found but has no vendor account configured. "
                    "Please link infrastructure to an infra_vendor_accounts_mst entry."
                )
            )

        logger.info(f"Using AWS credentials from vendor account: {infrastructure.infra_vendor_account.code}")

        # Clone auth_config and override region with service's actual AWS region identifier
        auth_config = infrastructure.infra_vendor_account.auth_config.copy()

        # Get the actual AWS region identifier (e.g., "ap-south-1" not "aws-ap-south-1")
        if service.region_custom:
            # For on-prem or custom regions, use as-is
            auth_config["region"] = service.region_custom
            logger.info(f"Using custom region: {service.region_custom}")
        elif service.region_ref:
            # For cloud vendors, use the actual region identifier from region_ref
            auth_config["region"] = service.region_ref.region_identifier
            logger.info(f"Using region from region_ref: {service.region_ref.region_identifier}")
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Service '{service.code}' has no region configured"
            )

        return auth_config

    def _build_ecr_repo_name(
        self,
        tenant_name: str,
        region: str,
        environment: str,
        service_name: str
    ) -> str:
        """
        Build ECR repository name following the naming convention:
        {tenant_name}_{region}_{env}_{service_name}

        All components are sanitized (lowercase, alphanumeric, hyphens only).

        Args:
            tenant_name: Tenant name
            region: AWS region
            environment: Environment (dev, staging, prod)
            service_name: Service name

        Returns:
            Sanitized ECR repository name
        """
        # Sanitize each component
        tenant_sanitized = sanitize_name(tenant_name)
        region_sanitized = sanitize_name(region)
        env_sanitized = sanitize_name(environment)
        service_sanitized = sanitize_name(service_name)

        # Build repository name
        repo_name = f"{tenant_sanitized}_{region_sanitized}_{env_sanitized}_{service_sanitized}"

        # ECR repository names must be lowercase
        repo_name = repo_name.lower()

        logger.info(f"Built ECR repository name: {repo_name}")
        return repo_name

    async def _generate_yaml_from_template(
        self,
        language_ref,
        pipeline_agent: PipelineAgentEnum,
        ecr_uri: str,
        iam_role_arn: str,
        region: str,
        service,
        folder: Optional[str],
        branch: str,
        environment: str,
        deployment_config: Dict[str, Any],
        infrastructure_config: Dict[str, Any],
        secrets_params: list,
        account_id: str
    ) -> tuple[str, Optional[str]]:
        """
        Generate CI/CD YAML from template with infrastructure-specific deployment steps.

        Extracts the template URL from language_ref.yaml_templates JSONB based on
        pipeline_agent, reads the template, replaces placeholders, and injects deployment steps.

        Args:
            language_ref: LanguageRef model instance with yaml_templates JSONB
            pipeline_agent: Pipeline agent enum (github_actions, gitlab_ci, etc.)
            ecr_uri: ECR repository URI
            iam_role_arn: IAM role ARN
            region: AWS region
            service: Service model instance (full object)
            folder: Optional folder path within repo
            branch: Git branch name
            environment: Environment
            deployment_config: Deployment configuration (CPU, memory, ports, IAM roles)
            infrastructure_config: Infrastructure locator (cluster_name, service_name, instance_id)
            secrets_params: List of secrets/parameters to auto-inject
            account_id: AWS account ID

        Returns:
            Generated YAML content as string

        Raises:
            HTTPException: If language doesn't support the pipeline agent or template file not found
        """
        # Get template URL from JSONB based on pipeline agent
        agent_key = pipeline_agent.value  # e.g., "github_actions"
        template_url = language_ref.yaml_templates.get(agent_key)

        if not template_url:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Language '{language_ref.name}' does not support pipeline agent '{pipeline_agent.value}'. "
                    f"Supported agents: {', '.join(language_ref.yaml_templates.keys())}"
                )
            )

        # Build template file path from URL
        # template_url is like "/templates/github-actions/python-3.12.yml"
        template_file = os.path.join(
            os.path.dirname(__file__), "..", "..",
            template_url.lstrip("/")  # Remove leading slash
        )

        # Read template file
        try:
            with open(template_file, 'r') as f:
                template_content = f.read()
        except FileNotFoundError:
            raise HTTPException(
                status_code=500,
                detail=f"YAML template not found for language: {language_ref.code}. Expected at: {template_file}"
            )
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to read YAML template: {str(e)}"
            )

        # Replace standard placeholders
        # SERVICE_CODE is used in env vars, so use sanitized service name
        sanitized_service_name = service.name.replace(" ", "_").replace("-", "_").lower()

        yaml_content = template_content
        yaml_content = yaml_content.replace("{{SERVICE_NAME}}", service.name)
        yaml_content = yaml_content.replace("{{SERVICE_CODE}}", sanitized_service_name)
        yaml_content = yaml_content.replace("{{ENVIRONMENT}}", environment)
        yaml_content = yaml_content.replace("{{BRANCH}}", branch)
        yaml_content = yaml_content.replace("{{ECR_REPOSITORY}}", ecr_uri)
        yaml_content = yaml_content.replace("{{AWS_ROLE_ARN}}", iam_role_arn)
        yaml_content = yaml_content.replace("{{AWS_REGION}}", region)

        # Handle folder (empty string if not provided)
        if folder:
            yaml_content = yaml_content.replace("{{FOLDER}}", folder)
            # For path filters - keep the paths filter
            yaml_content = yaml_content.replace("{{FOLDER_PATH_FILTER}}", f"    paths:\n      - '{folder}/**'")
        else:
            yaml_content = yaml_content.replace("{{FOLDER}}", ".")
            # Remove path filter entirely when no folder specified
            yaml_content = yaml_content.replace("{{FOLDER_PATH_FILTER}}", "")

        # Generate deployment step based on infrastructure type
        deployment_step, task_definition_json = await self._generate_deployment_step(
            service=service,
            deployment_config=deployment_config,
            infrastructure_config=infrastructure_config,
            secrets_params=secrets_params,
            ecr_repo_url=ecr_uri,
            account_id=account_id
        )

        # Replace deployment placeholder
        yaml_content = yaml_content.replace("{{DEPLOYMENT_STEP}}", deployment_step)

        logger.info(f"Generated YAML from template: {language_ref.code}")
        return (yaml_content, task_definition_json)

    async def _get_service_secrets_and_params(
        self,
        service_code: str,
        environment
    ) -> list:
        """
        Fetch all active secrets/parameters for service in given environment.

        Args:
            service_code: Service code
            environment: Environment enum (dev/staging/prod)

        Returns:
            List of AwsSecretsParametersMstModel instances
        """
        return await self.secrets_params_repo.get_by_service_code_and_environment(
            service_code=service_code,
            environment=environment
        )

    async def _generate_deployment_step(
        self,
        service,
        deployment_config: Dict[str, Any],
        infrastructure_config: Dict[str, Any],
        secrets_params: list,
        ecr_repo_url: str,
        account_id: str
    ) -> tuple[str, Optional[str]]:
        """
        Generate deployment step YAML based on infrastructure type.
        Delegates to appropriate deployment service.

        Args:
            service: Service model instance
            deployment_config: Deployment configuration (CPU, memory, ports, IAM roles)
            infrastructure_config: Infrastructure locator (cluster_name, service_name, instance_id)
            secrets_params: List of secrets/parameters to auto-inject
            ecr_repo_url: ECR repository URL
            account_id: AWS account ID

        Returns:
            Tuple of (yaml_string, task_definition_json)
            task_definition_json is None for non-ECS deployments
        """
        infra_type = service.infrastructuretype_ref_code

        if infra_type == "ecs_fargate_infrastructuretype_ref":
            ecs_svc = EcsDeploymentService()
            yaml_content, task_def_json = ecs_svc.generate_deployment_yaml(
                service_code=service.code,
                service_name=service.name,
                environment=str(service.environment) if hasattr(service, 'environment') else 'prod',
                ecr_repo_url=ecr_repo_url,
                deployment_config=deployment_config,
                infrastructure_config=infrastructure_config,
                secrets_params=secrets_params,
                is_fargate=True,
                account_id=account_id
            )
            return (yaml_content, task_def_json)

        elif infra_type == "ecs_ec2_infrastructuretype_ref":
            ecs_svc = EcsDeploymentService()
            yaml_content, task_def_json = ecs_svc.generate_deployment_yaml(
                service_code=service.code,
                service_name=service.name,
                environment=str(service.environment) if hasattr(service, 'environment') else 'prod',
                ecr_repo_url=ecr_repo_url,
                deployment_config=deployment_config,
                infrastructure_config=infrastructure_config,
                secrets_params=secrets_params,
                is_fargate=False,
                account_id=account_id
            )
            return (yaml_content, task_def_json)

        elif infra_type == "ec2_infrastructuretype_ref":
            ec2_svc = Ec2DeploymentService()
            yaml_content = ec2_svc.generate_deployment_yaml(
                service_code=service.code,
                service_name=service.name,
                deployment_config=deployment_config,
                infrastructure_config=infrastructure_config,
                secrets_params=secrets_params
            )
            return (yaml_content, None)

        else:
            # Unsupported infrastructure type
            yaml_content = """
- name: Deployment Not Configured
  run: |
    echo "⚠️ Automated deployment not available for infrastructure type"
    echo "Image built and pushed to ECR successfully"
    echo "ECR Image: ${{ steps.build-image.outputs.image }}"
"""
            return (yaml_content, None)

    async def _commit_yaml_to_github(
        self,
        yaml_content: str,
        github_repository: str,
        branch_name: str,
        service_name: str,
        environment: str,
        github_pat: str
    ) -> Optional[Dict[str, Any]]:
        """
        Commit the generated YAML workflow file to GitHub repository.

        Args:
            yaml_content: Generated YAML content
            github_repository: Repository in format "owner/repo"
            branch_name: Target branch
            service_name: Service name
            environment: Environment
            github_pat: GitHub Personal Access Token

        Returns:
            Dict with commit info (commit_sha, file_path, commit_url) or None if failed
        """
        from app.integrations.github_integration import GitHubIntegration
        from app.core.config import settings

        try:
            # Parse owner and repo from github_repository
            if "/" not in github_repository:
                logger.error(f"Invalid GitHub repository format: {github_repository}. Expected 'owner/repo'")
                return None

            owner, repo = github_repository.split("/", 1)

            # Generate workflow filename
            filename = generate_workflow_filename(service_name, environment)
            file_path = f".github/workflows/{filename}"

            # Generate commit message
            commit_message = generate_commit_message(service_name, environment)

            logger.info(f"Committing workflow file to GitHub: {github_repository}/{file_path}")

            # Commit file to GitHub
            result = GitHubIntegration.commit_workflow_file(
                token=github_pat,
                base_url=settings.github_base_url,
                owner=owner,
                repo=repo,
                branch=branch_name,
                file_path=file_path,
                content=yaml_content,
                message=commit_message
            )

            logger.info(f"Successfully committed workflow file: {result['file_path']}")
            return result

        except Exception as e:
            logger.error(f"Failed to commit workflow file to GitHub: {str(e)}", exc_info=True)
            return None

    async def _commit_file_to_github(
        self,
        file_content: str,
        file_path: str,
        github_repository: str,
        branch_name: str,
        commit_message: str,
        github_pat: str
    ) -> Optional[Dict[str, Any]]:
        """
        Commit a file to GitHub repository (creates versioned files if exists).

        Args:
            file_content: File content to commit
            file_path: Path where file should be created in repo (e.g., "deployment/task-definition.json")
            github_repository: Repository in format "owner/repo"
            branch_name: Target branch
            commit_message: Commit message
            github_pat: GitHub Personal Access Token

        Returns:
            Dict with commit info or None if failed
        """
        from app.integrations.github_integration import GitHubIntegration
        from app.core.config import settings

        try:
            # Parse owner and repo from github_repository
            if "/" not in github_repository:
                logger.error(f"Invalid GitHub repository format: {github_repository}. Expected 'owner/repo'")
                return None

            owner, repo = github_repository.split("/", 1)

            logger.info(f"Committing file to GitHub: {github_repository}/{file_path}")

            # Commit file to GitHub
            result = GitHubIntegration.commit_workflow_file(
                token=github_pat,
                base_url=settings.github_base_url,
                owner=owner,
                repo=repo,
                branch=branch_name,
                file_path=file_path,
                content=file_content,
                message=commit_message
            )

            logger.info(f"Successfully committed file: {result['file_path']}")
            return result

        except Exception as e:
            logger.error(f"Failed to commit file to GitHub: {str(e)}", exc_info=True)
            return None

    async def _update_or_create_file_in_github(
        self,
        file_content: str,
        file_path: str,
        github_repository: str,
        branch_name: str,
        commit_message: str,
        github_pat: str
    ) -> Optional[Dict[str, Any]]:
        """
        Update an existing file or create it in GitHub repository (overwrites if exists).

        Args:
            file_content: File content to commit
            file_path: Path where file should be created/updated in repo
            github_repository: Repository in format "owner/repo"
            branch_name: Target branch
            commit_message: Commit message
            github_pat: GitHub Personal Access Token

        Returns:
            Dict with commit info or None if failed
        """
        from app.integrations.github_integration import GitHubIntegration
        from app.core.config import settings

        try:
            # Parse owner and repo from github_repository
            if "/" not in github_repository:
                logger.error(f"Invalid GitHub repository format: {github_repository}. Expected 'owner/repo'")
                return None

            owner, repo = github_repository.split("/", 1)

            logger.info(f"Updating/creating file in GitHub: {github_repository}/{file_path}")

            # Update or create file in GitHub
            result = GitHubIntegration.update_or_create_file(
                token=github_pat,
                base_url=settings.github_base_url,
                owner=owner,
                repo=repo,
                branch=branch_name,
                file_path=file_path,
                content=file_content,
                message=commit_message
            )

            logger.info(f"Successfully updated/created file: {result['file_path']}")
            return result

        except Exception as e:
            logger.error(f"Failed to update/create file in GitHub: {str(e)}", exc_info=True)
            return None

    async def _commit_pipeline_files_batch(
        self,
        yaml_content: str,
        task_definition_json: Optional[str],
        github_repository: str,
        branch_name: str,
        service_name: str,
        environment: str,
        github_pat: str
    ) -> Optional[Dict[str, Any]]:
        """
        Commit workflow YAML and optionally task definition in a SINGLE batch commit.
        This prevents triggering existing workflows multiple times.

        Args:
            yaml_content: Generated YAML workflow content
            task_definition_json: Optional ECS task definition JSON content
            github_repository: Repository in format "owner/repo"
            branch_name: Target branch
            service_name: Service name
            environment: Environment
            github_pat: GitHub Personal Access Token

        Returns:
            Dict with commit info (commit_sha, file_path, commit_url) or None if failed
        """
        from app.integrations.github_integration import GitHubIntegration
        from app.core.config import settings

        try:
            # Parse owner and repo from github_repository
            if "/" not in github_repository:
                logger.error(f"Invalid GitHub repository format: {github_repository}. Expected 'owner/repo'")
                return None

            owner, repo = github_repository.split("/", 1)

            # Prepare list of files to commit
            files_to_commit = []

            # 1. Always include the workflow YAML file
            workflow_filename = generate_workflow_filename(service_name, environment)
            workflow_file_path = f".github/workflows/{workflow_filename}"
            files_to_commit.append({
                "path": workflow_file_path,
                "content": yaml_content
            })

            # 2. Optionally include task definition JSON (for ECS deployments)
            if task_definition_json:
                sanitized_service_name = service_name.replace(" ", "-").replace("_", "-").lower()
                task_def_file_path = f"deployment/{sanitized_service_name}-task-definition.json"
                files_to_commit.append({
                    "path": task_def_file_path,
                    "content": task_definition_json
                })

            # Generate commit message
            if len(files_to_commit) == 1:
                commit_message = generate_commit_message(service_name, environment)
            else:
                commit_message = f"Add CI/CD pipeline for {service_name} ({environment})"

            logger.info(f"Batch committing {len(files_to_commit)} file(s) to GitHub: {github_repository}")
            for file in files_to_commit:
                logger.info(f"  - {file['path']}")

            # Commit all files in a single batch
            result = GitHubIntegration.commit_multiple_files(
                token=github_pat,
                base_url=settings.github_base_url,
                owner=owner,
                repo=repo,
                branch=branch_name,
                files=files_to_commit,
                message=commit_message
            )

            logger.info(f"Successfully batch committed {len(files_to_commit)} files: {result['commit_sha']}")

            # Return result with workflow file path for backward compatibility
            return {
                "commit_sha": result["commit_sha"],
                "file_path": workflow_file_path,  # Primary workflow file path
                "commit_url": result["commit_url"],
                "files_committed": result["files_committed"]
            }

        except Exception as e:
            logger.error(f"Failed to batch commit files to GitHub: {str(e)}", exc_info=True)
            return None

    async def run_pipeline(self, pipeline_code: str) -> Dict[str, Any]:
        """
        Trigger a pipeline run via empty commit.

        This method:
        1. Fetches the pipeline by code
        2. Creates a PipelineRunTrack record with PENDING status
        3. Creates an empty commit to trigger the GitHub Actions workflow
        4. Updates the run track with commit SHA or error message

        Args:
            pipeline_code: Unique code of the pipeline to run

        Returns:
            Dict with run details:
            - status: success/error
            - message: Descriptive message
            - run_code: Unique code for the run
            - run_status: Pipeline run status
            - commit_sha: GitHub commit SHA (if successful)
            - commit_url: URL to view the commit
            - error_message: Error message (if failed)

        Raises:
            HTTPException: If pipeline not found or validation fails
        """
        from app.repository.pipeline_mst_repository import PipelineMstRepository
        from app.repository.pipeline_run_track_repository import PipelineRunTrackRepository
        from app.integrations.github_integration import GitHubIntegration
        from app.core.config import settings
        from datetime import datetime
        import time

        pipeline_repo = PipelineMstRepository(self.db)
        run_track_repo = PipelineRunTrackRepository(self.db)

        # Step 1: Fetch pipeline by code
        logger.info(f"Fetching pipeline with code: {pipeline_code}")
        pipeline = await pipeline_repo.get_by_code(pipeline_code)

        if not pipeline:
            logger.error(f"Pipeline not found: {pipeline_code}")
            raise HTTPException(
                status_code=404,
                detail=f"Pipeline with code '{pipeline_code}' not found"
            )

        if not pipeline.is_active:
            raise HTTPException(
                status_code=400,
                detail=f"Pipeline '{pipeline_code}' is not active"
            )

        # Step 2: Generate unique run code
        run_code = generate_run_code(pipeline_code)
        logger.info(f"Generated run code: {run_code}")

        # Step 3: Create PipelineRunTrack record FIRST with PENDING status
        logger.info(f"Creating pipeline run track record: {run_code}")
        run_track = await run_track_repo.create(
            pipeline_mst_code=pipeline_code,
            code=run_code,
            status=PipelineRunStatusEnum.PENDING,
            log_url=None,
            commit_sha=None,
            github_run_id=None,
            error_message=None
        )

        # Step 4: Attempt to create empty commit
        try:
            # Extract repo owner and name from repo_url
            owner, repo = parse_repo_url(pipeline.repo_url)

            logger.info(f"Triggering pipeline via empty commit for {owner}/{repo} on branch {pipeline.repo_branch}")

            # Get GitHub PAT from pipeline_vendor via hierarchical lookup
            # This ensures we use the same token that was used during pipeline creation
            github_pat = await self._get_github_token_for_pipeline(pipeline_code)

            # Generate commit message
            commit_message = f"[CI] Run pipeline - {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}"

            # Create empty commit
            result = GitHubIntegration.create_empty_commit(
                token=github_pat,
                base_url=settings.github_base_url,
                owner=owner,
                repo=repo,
                branch=pipeline.repo_branch,
                message=commit_message
            )

            commit_sha = result.get("commit_sha")
            commit_url = result.get("commit_url")

            logger.info(f"Empty commit created successfully: {commit_sha}")

            # Step 5: Try to fetch workflow run details (with retry)
            # GitHub Actions may take a few seconds to create the workflow run
            import asyncio
            workflow_run_url = None
            github_run_id = None
            workflow_status = None
            run_status = PipelineRunStatusEnum.PENDING  # Default status

            for attempt in range(3):  # Try 3 times
                if attempt > 0:
                    await asyncio.sleep(2)  # Wait 2 seconds between attempts

                workflow_run = GitHubIntegration.get_workflow_runs_by_commit(
                    token=github_pat,
                    base_url=settings.github_base_url,
                    owner=owner,
                    repo=repo,
                    commit_sha=commit_sha
                )

                if workflow_run:
                    workflow_run_url = workflow_run.get("run_url")
                    github_run_id = workflow_run.get("run_id")
                    workflow_status = workflow_run.get("status")
                    conclusion = workflow_run.get("conclusion")
                    logger.info(f"Found workflow run: {github_run_id} at {workflow_run_url}, status: {workflow_status}")

                    # Map GitHub workflow status to our pipeline run status
                    run_status = map_github_status(workflow_status, conclusion)

                    break
                else:
                    logger.info(f"Workflow run not found yet (attempt {attempt + 1}/3)")

            # Step 6: Update run track with commit SHA, workflow details, and status
            await run_track_repo.update(
                code=run_code,
                commit_sha=commit_sha,
                log_url=workflow_run_url,
                github_run_id=github_run_id,
                status=run_status
            )

            # Step 7: Start background polling task to update status as workflow progresses
            # Start background polling task
            # This runs independently and doesn't block the API response
            start_pipeline_polling(
                run_code=run_code,
                pipeline_code=pipeline_code,
                commit_sha=commit_sha,
                owner=owner,
                repo=repo,
                db_session=self.db,
                github_token=github_pat  # Use the token from pipeline_vendor hierarchical lookup
            )

            return {
                "status": "success",
                "message": "Pipeline run triggered successfully via empty commit",
                "run_code": run_code,
                "run_status": run_status.value,
                "commit_sha": commit_sha,
                "commit_url": commit_url,
                "log_url": workflow_run_url,
                "error_message": None
            }

        except Exception as e:
            error_msg = str(e)
            logger.error(f"Failed to trigger pipeline: {error_msg}", exc_info=True)

            # Update run track with error
            await run_track_repo.update(
                code=run_code,
                status=PipelineRunStatusEnum.FAILED,
                error_message=error_msg
            )

            return {
                "status": "error",
                "message": f"Failed to trigger pipeline: {error_msg}",
                "run_code": run_code,
                "run_status": PipelineRunStatusEnum.FAILED.value,
                "commit_sha": None,
                "commit_url": None,
                "log_url": None,
                "error_message": error_msg
            }

    async def get_pipelines_by_service(
        self,
        service_mst_code: str,
        skip: int = 0,
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Get all pipelines for a specific service with related data.

        This method fetches pipelines with JOINed data from:
        - pipeline_vendor_mst (for pipeline_agent_enum)
        - language_ref (for language name)

        Args:
            service_mst_code: Service code to filter pipelines
            skip: Number of records to skip for pagination
            limit: Maximum number of records to return

        Returns:
            Dict containing:
            - total: Total count of pipelines for the service
            - pipelines: List of pipeline detail dictionaries

        Raises:
            HTTPException: If validation fails or database error occurs
        """
        try:
            logger.info(f"Fetching pipelines for service: {service_mst_code}")

            # Call repository method
            result = await self.pipeline_repo.get_pipelines_by_service(
                service_mst_code=service_mst_code,
                skip=skip,
                limit=limit
            )

            logger.info(f"Found {result['total']} pipelines for service {service_mst_code}")
            return result

        except Exception as e:
            logger.error(f"Error fetching pipelines for service {service_mst_code}: {str(e)}", exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to fetch pipelines: {str(e)}"
            )

    async def get_pipeline_run_history(
        self,
        pipeline_mst_code: Optional[str] = None,
        skip: int = 0,
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Get pipeline run history with optional filtering by pipeline code.

        Args:
            pipeline_mst_code: Optional pipeline code to filter runs (None = all runs)
            skip: Number of records to skip for pagination
            limit: Maximum number of records to return

        Returns:
            Dict containing:
            - total: Total count of pipeline runs
            - runs: List of run history dictionaries

        Raises:
            HTTPException: If database error occurs
        """
        try:
            logger.info(f"Fetching pipeline run history" + (f" for pipeline: {pipeline_mst_code}" if pipeline_mst_code else " (all pipelines)"))

            # Initialize run track repository
            from app.repository.pipeline_run_track_repository import PipelineRunTrackRepository
            run_track_repo = PipelineRunTrackRepository(self.db)

            # Call repository method
            result = await run_track_repo.get_run_history(
                pipeline_mst_code=pipeline_mst_code,
                skip=skip,
                limit=limit
            )

            # Transform model instances to dictionaries
            runs_data = []
            for run in result["runs"]:
                runs_data.append({
                    "id": run.id,
                    "pipeline_mst_code": run.pipeline_mst_code,
                    "code": run.code,
                    "status": run.status.value if hasattr(run.status, 'value') else run.status,
                    "log_url": run.log_url,
                    "created_at": run.created_at,
                    "updated_at": run.updated_at,
                    "commit_sha": run.commit_sha,
                    "github_run_id": run.github_run_id,
                    "error_message": run.error_message
                })

            logger.info(f"Found {result['total']} pipeline runs")
            return {
                "total": result["total"],
                "runs": runs_data
            }

        except Exception as e:
            logger.error(f"Error fetching pipeline run history: {str(e)}", exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to fetch pipeline run history: {str(e)}"
            )
