"""
ECS Deployment Service
Handles ECS-specific deployment logic for Fargate and EC2 launch types.
"""
import json
import os
from string import Template
from typing import List, Dict, Any, Optional
from app.db.models.aws_secrets_parameters_mst_model import AWSSecretsParametersMstModel


class EcsDeploymentService:
    """Handle all ECS-specific deployment logic."""

    # Phase 1: Hardcoded task execution role
    # Phase 2: Auto-create per service with scoped permissions
    TASK_EXECUTION_ROLE_ARN_TEMPLATE = "arn:aws:iam::{account_id}:role/ecsTaskExecutionRole"

    # Phase 1: Hardcoded task role (application-level AWS access)
    # Phase 2: Auto-create per service with scoped permissions
    TASK_ROLE_ARN_TEMPLATE = "arn:aws:iam::{account_id}:role/Alsam-ssm-poc-role"

    # TODO: Remove these hardcoded defaults once network configuration is properly set in infrastructure_mst
    # Phase 1: Default network configuration for ap-south-1
    DEFAULT_SUBNETS = [
        "subnet-0fff1e0a8fa0cf48f",
        "subnet-082df218bbbb676a2",
        "subnet-0ce49792a129b7358"
    ]
    DEFAULT_SECURITY_GROUPS = ["sg-098e8b529f64efb03"]
    DEFAULT_ASSIGN_PUBLIC_IP = "ENABLED"

    def get_task_execution_role_arn(self, account_id: str) -> str:
        """
        Get task execution role ARN.

        Phase 1: Returns hardcoded role ARN
        Phase 2: Will auto-create service-specific role with:
        - ECR pull permissions
        - CloudWatch Logs write
        - Secrets Manager read (scoped to: arn:aws:secretsmanager:region:account:secret:tenant/env/region/service/*)
        - SSM Parameter Store read (scoped to: arn:aws:ssm:region:account:parameter/tenant/env/region/service/*)

        Args:
            account_id: AWS account ID

        Returns:
            Task execution role ARN
        """
        # TODO Phase 2: Auto-create service-specific task execution role
        # TODO Phase 2: Scope secret permissions to service path only
        return self.TASK_EXECUTION_ROLE_ARN_TEMPLATE.format(account_id=account_id)

    def get_task_role_arn(self, account_id: str) -> str:
        """
        Get task role ARN (for application-level AWS access).

        Phase 1: Returns hardcoded role ARN
        Phase 2: Will auto-create service-specific role with scoped permissions
        based on application needs (S3, DynamoDB, SQS, etc.)

        Args:
            account_id: AWS account ID

        Returns:
            Task role ARN
        """
        # TODO Phase 2: Auto-create service-specific task role
        return self.TASK_ROLE_ARN_TEMPLATE.format(account_id=account_id)

    def generate_task_definition_json(
        self,
        service_code: str,
        service_name: str,
        environment: str,
        ecr_repo_url: str,
        deployment_config: Dict[str, Any],
        infrastructure_config: Dict[str, Any],
        secrets_params: List[AWSSecretsParametersMstModel],
        is_fargate: bool,
        account_id: str
    ) -> str:
        """
        Generate ECS task definition JSON with auto-injected secrets using template.

        Args:
            service_code: Service code
            service_name: Service name (human-readable)
            environment: Environment (dev/staging/prod)
            ecr_repo_url: ECR repository URL
            deployment_config: Deployment configuration from pipeline_mst
            infrastructure_config: Infrastructure locator from infrastructure_mst
            secrets_params: List of secrets/parameters from database
            is_fargate: True for Fargate, False for EC2 launch type
            account_id: AWS account ID

        Returns:
            JSON string of ECS task definition
        """
        # Load task definition template
        template_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "templates",
            "ecs",
            "task-definition-template.json"
        )

        with open(template_path, "r") as f:
            template_content = f.read()

        # Build secrets list from database
        secrets_list = self._build_secrets_list(secrets_params)

        # Sanitize service name for use in resource names (replace spaces and underscores with hyphens)
        # ECS resources use hyphens as the standard separator
        sanitized_service_name = service_name.replace(" ", "-").replace("_", "-").lower()

        # Get config with defaults
        cpu = deployment_config.get("cpu", "512")
        memory = deployment_config.get("memory", "1024")
        container_port = deployment_config.get("container_port", 8080)
        region = infrastructure_config.get("region", "us-east-1")

        # Get IAM roles
        task_execution_role_arn = deployment_config.get(
            "task_execution_role_arn",
            self.get_task_execution_role_arn(account_id)
        )
        task_role_arn = deployment_config.get(
            "task_role_arn",
            self.get_task_role_arn(account_id)
        )

        # Render template with placeholders
        template = Template(template_content)
        rendered_json = template.substitute(
            SERVICE_NAME=sanitized_service_name,
            ENVIRONMENT=environment,
            ECR_IMAGE_URL=f"{ecr_repo_url}:latest",
            CPU=str(cpu),  # Task-level CPU must be string
            MEMORY=str(memory),  # Task-level memory must be string
            CONTAINER_PORT=str(container_port),  # Will be integer in JSON
            AWS_REGION=region,
            TASK_EXECUTION_ROLE_ARN=task_execution_role_arn,
            TASK_ROLE_ARN=task_role_arn
        )

        # Parse JSON to inject secrets and set dynamic values
        task_def = json.loads(rendered_json)
        task_def["containerDefinitions"][0]["secrets"] = secrets_list
        # Set container-level CPU and memory as integers
        task_def["containerDefinitions"][0]["cpu"] = int(cpu)
        task_def["containerDefinitions"][0]["memory"] = int(memory)
        # Set requiresCompatibilities based on launch type
        task_def["requiresCompatibilities"] = ["FARGATE" if is_fargate else "EC2"]

        return json.dumps(task_def, indent=2)

    def generate_deployment_yaml(
        self,
        service_code: str,
        service_name: str,
        environment: str,
        ecr_repo_url: str,
        deployment_config: Dict[str, Any],
        infrastructure_config: Dict[str, Any],
        secrets_params: List[AWSSecretsParametersMstModel],
        is_fargate: bool,
        account_id: str
    ) -> tuple[str, str]:
        """
        Generate GitHub Actions YAML steps for ECS deployment and task definition JSON using templates.

        Returns YAML string with steps to:
        1. Register task definition with ECS (reads from committed task-definition.json)
        2. Update ECS service with new task definition
        3. Wait for service to stabilize

        Args:
            service_code: Service code (UUID)
            service_name: Service name (human-readable, used for ECS service name)
            environment: Environment (dev/staging/prod)
            ecr_repo_url: ECR repository URL
            deployment_config: Deployment configuration
            infrastructure_config: Infrastructure locator
            secrets_params: List of secrets/parameters
            is_fargate: True for Fargate, False for EC2
            account_id: AWS account ID

        Returns:
            Tuple of (yaml_string, task_definition_json)
        """
        # Generate task definition using template
        task_def_json = self.generate_task_definition_json(
            service_code=service_code,
            service_name=service_name,
            environment=environment,
            ecr_repo_url=ecr_repo_url,
            deployment_config=deployment_config,
            infrastructure_config=infrastructure_config,
            secrets_params=secrets_params,
            is_fargate=is_fargate,
            account_id=account_id
        )

        # Load deployment step template
        template_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "templates",
            "github-actions",
            "deployment-steps",
            "ecs-deployment.yml"
        )

        with open(template_path, "r") as f:
            template_content = f.read()

        # Get infrastructure config with defaults
        cluster_name = infrastructure_config.get("cluster_name", "default")
        sanitized_service_name = service_name.replace(" ", "-").replace("_", "-").lower()
        ecs_service_name = infrastructure_config.get("service_name", f"{sanitized_service_name}-{environment}")

        # Extract network configuration with hardcoded defaults
        subnets = infrastructure_config.get("subnets", self.DEFAULT_SUBNETS)
        security_groups = infrastructure_config.get("security_groups", self.DEFAULT_SECURITY_GROUPS)

        # Format network configuration for AWS CLI
        subnets_str = ",".join(subnets)
        security_groups_str = ",".join(security_groups)

        # Determine launch type and assign public IP
        launch_type = "FARGATE" if is_fargate else "EC2"

        # Assign public IP only for Fargate (EC2 launch type doesn't support it)
        if is_fargate:
            assign_public_ip = infrastructure_config.get("assign_public_ip", self.DEFAULT_ASSIGN_PUBLIC_IP)
            assign_public_ip_str = f",assignPublicIp={assign_public_ip}"
        else:
            assign_public_ip_str = ""

        # Build service-specific task definition file path (shared across environments)
        task_def_file_path = f"deployment/{sanitized_service_name}-task-definition.json"

        # Render deployment step template
        template = Template(template_content)
        yaml_content = template.substitute(
            SERVICE_NAME=sanitized_service_name,
            ENVIRONMENT=environment,
            ECS_SERVICE=ecs_service_name,
            ECS_CLUSTER=cluster_name,
            LAUNCH_TYPE=launch_type,
            SUBNETS=subnets_str,
            SECURITY_GROUPS=security_groups_str,
            ASSIGN_PUBLIC_IP=assign_public_ip_str,
            TASK_DEFINITION_FILE=task_def_file_path
        )

        return (yaml_content, task_def_json)

    def _build_secrets_list(self, secrets_params: List[AWSSecretsParametersMstModel]) -> List[Dict[str, str]]:
        """
        Convert database secrets/parameters to ECS secrets format.

        ECS will fetch these values at container startup using the Task Execution Role.

        Args:
            secrets_params: List of secrets/parameters from database

        Returns:
            List of {"name": "ENV_VAR", "valueFrom": "arn:..."} objects
        """
        secrets_list = []

        for item in secrets_params:
            # Convert name to valid environment variable format
            env_var_name = item.name.upper().replace('-', '_').replace(' ', '_')

            # Add to secrets list (ECS will fetch using Task Execution Role)
            secrets_list.append({
                "name": env_var_name,
                "valueFrom": item.resource_arn
            })

        return secrets_list
