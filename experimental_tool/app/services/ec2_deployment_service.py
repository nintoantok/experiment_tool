"""
EC2 Deployment Service
Handles EC2-specific deployment logic using AWS Systems Manager.
"""
import os
from string import Template
from typing import List, Dict, Any, Tuple
from app.db.models.aws_secrets_parameters_mst_model import AWSSecretsParametersMstModel


class Ec2DeploymentService:
    """Handle all EC2-specific deployment logic."""

    def generate_deployment_script(
        self,
        service_code: str,
        service_name: str,
        deployment_config: Dict[str, Any],
        infrastructure_config: Dict[str, Any],
        secrets_params: List[AWSSecretsParametersMstModel]
    ) -> str:
        """
        Generate bash deployment script for EC2.

        Script will:
        1. Login to ECR
        2. Pull new Docker image
        3. Fetch secrets from AWS
        4. Stop old container
        5. Start new container with secrets
        6. Verify deployment

        Args:
            service_code: Service code
            service_name: Service name (human-readable)
            deployment_config: Deployment config from pipeline_mst
            infrastructure_config: Infrastructure locator from infrastructure_mst
            secrets_params: List of secrets/parameters

        Returns:
            Bash script string
        """
        # Generate secret fetch commands and env var flags
        fetch_commands, env_flags = self._build_secret_fetch_commands(
            secrets_params=secrets_params,
            region=infrastructure_config.get("region", "us-east-1")
        )

        # Sanitize service name for use in container names (replace spaces and hyphens with underscores)
        # Docker container names only allow alphanumeric and underscores
        sanitized_service_name = service_name.replace(" ", "_").replace("-", "_").lower()
        container_name = f"{sanitized_service_name}-container"
        container_port = deployment_config.get("container_port", 8080)
        region = infrastructure_config.get("region", "us-east-1")

        # Build JSON array elements for SSM commands
        # First command exports IMAGE_URI (will be substituted by bash heredoc with actual value)
        # Subsequent commands use $IMAGE_URI which will be available in the SSM session
        commands = [
            '"set -e"',
            '"export IMAGE_URI=\\"$IMAGE_URI\\""',  # Bash heredoc substitutes $IMAGE_URI with actual image
            f'"echo \\"=========================================\\""',
            f'"echo \\"Starting deployment for {service_name}\\""',
            f'"echo \\"=========================================\\""',
            f'"echo \\"Authenticating with Amazon ECR...\\""',
            f'"REGISTRY=$(echo $IMAGE_URI | cut -d\\"/\\" -f1)"',
            f'"aws ecr get-login-password --region {region} | docker login --username AWS --password-stdin $REGISTRY"',
            f'"echo \\"Pulling Docker image: $IMAGE_URI\\""',
            f'"docker pull $IMAGE_URI"',
            f'"echo \\"Fetching secrets and parameters...\\""',
        ]

        # Add secret fetch commands
        if fetch_commands.strip():
            for line in fetch_commands.strip().split('\n'):
                if line.strip():
                    commands.append(f'"{line.strip()}"')

        # Add container deployment commands
        commands.extend([
            f'"echo \\"Stopping old container...\\""',
            f'"docker stop {container_name} || true"',
            f'"docker rm {container_name} || true"',
            f'"echo \\"Starting new container...\\""',
            f'"docker run -d --name {container_name} --restart unless-stopped -p {container_port}:{container_port} {env_flags} $IMAGE_URI"',
            f'"echo \\"Waiting for container to start...\\""',
            '"sleep 5"',
            f'"echo \\"Checking container status...\\""',
            f'"docker ps -a | grep {container_name}"',
            f'"echo \\"Container logs:\\""',
            f'"docker logs --tail 20 {container_name}"',
            f'"echo \\"Cleaning up old images...\\""',
            '"docker image prune -f --filter \\"until=72h\\" || true"',
            f'"echo \\"Deployment completed successfully\\""'
        ])

        # Join with proper JSON formatting and add leading indentation
        script = '              ' + ',\n              '.join(commands)
        return script

    def generate_deployment_yaml(
        self,
        service_code: str,
        service_name: str,
        deployment_config: Dict[str, Any],
        infrastructure_config: Dict[str, Any],
        secrets_params: List[AWSSecretsParametersMstModel]
    ) -> str:
        """
        Generate GitHub Actions YAML for EC2 deployment via SSM using template.

        Uses AWS Systems Manager Run Command to execute deployment script.

        Args:
            service_code: Service code
            service_name: Service name (human-readable)
            deployment_config: Deployment config
            infrastructure_config: Infrastructure config with instance_id
            secrets_params: Secrets/parameters list

        Returns:
            YAML string for deployment steps
        """
        # Generate deployment script
        deployment_script = self.generate_deployment_script(
            service_code=service_code,
            service_name=service_name,
            deployment_config=deployment_config,
            infrastructure_config=infrastructure_config,
            secrets_params=secrets_params
        )

        # Load deployment step template
        template_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "templates",
            "github-actions",
            "deployment-steps",
            "ec2-deployment.yml"
        )

        with open(template_path, "r") as f:
            template_content = f.read()

        instance_id = infrastructure_config.get("instance_id")
        region = infrastructure_config.get("region", "us-east-1")

        # Render template with placeholders
        # Note: Using $$ in template for GitHub Actions variables to escape Template substitution
        template = Template(template_content)
        yaml_content = template.substitute(
            INSTANCE_ID=instance_id,
            AWS_REGION=region,
            DEPLOYMENT_SCRIPT=deployment_script
        )

        return yaml_content

    def _build_secret_fetch_commands(
        self,
        secrets_params: List[AWSSecretsParametersMstModel],
        region: str
    ) -> Tuple[str, str]:
        """
        Generate AWS CLI commands to fetch secrets and docker env flags.

        Args:
            secrets_params: List of secrets/parameters
            region: AWS region

        Returns:
            Tuple of (fetch_commands_string, env_flags_string)
        """
        fetch_commands = []
        env_flags = []

        for item in secrets_params:
            env_var_name = item.name.upper().replace('-', '_').replace(' ', '_')

            if item.resource_type == "secret":
                # Fetch from Secrets Manager
                fetch_commands.append(f"""
echo "Fetching secret: {item.name}"
{env_var_name}=$(aws secretsmanager get-secret-value \\
  --secret-id "{item.resource_arn}" \\
  --query 'SecretString' \\
  --output text \\
  --region {region})
""")
                env_flags.append(f'-e {env_var_name}="${{{env_var_name}}}"')

            elif item.resource_type == "parameter":
                # Fetch from SSM Parameter Store
                fetch_commands.append(f"""
echo "Fetching parameter: {item.name}"
{env_var_name}=$(aws ssm get-parameter \\
  --name "{item.full_resource_path}" \\
  --with-decryption \\
  --query 'Parameter.Value' \\
  --output text \\
  --region {region})
""")
                env_flags.append(f'-e {env_var_name}="${{{env_var_name}}}"')

        return (''.join(fetch_commands), ' '.join(env_flags))
