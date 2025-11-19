"""
Template Service for rendering Terragrunt configurations
"""
from pathlib import Path
from string import Template
import re


class TemplateService:
    """Service for rendering infrastructure-as-code templates"""

    def __init__(self):
        """Initialize template service with templates directory"""
        # templates directory is at project root/templates (not app/templates)
        self.templates_dir = Path(__file__).parent.parent.parent / "templates"

    def render_s3_terragrunt(self, identifier: str) -> str:
        """
        Render S3 Terragrunt template with user-provided identifier.

        The template contains ${identifier} placeholders which will be replaced
        with the actual bucket identifier. All other values (organization, env,
        region, index) are pulled from env.hcl via include blocks and remain as-is.

        Args:
            identifier: Bucket identifier/name (e.g., "customer-data", "app-logs")

        Returns:
            str: Rendered terragrunt.hcl content with identifier filled in

        Raises:
            FileNotFoundError: If template file doesn't exist
            ValueError: If identifier is empty or invalid

        Example:
            >>> service = TemplateService()
            >>> config = service.render_s3_terragrunt("customer-data")
            >>> # Returns full terragrunt.hcl with identifier = "customer-data"
        """
        # Validate identifier
        if not identifier or not identifier.strip():
            raise ValueError("Identifier cannot be empty")

        # Clean identifier (remove spaces, lowercase, replace special chars)
        identifier = identifier.strip().lower().replace(" ", "-")

        # Path to S3 template
        template_path = self.templates_dir / "terragrunt" / "s3" / "terragrunt.hcl"

        # Check if template exists
        if not template_path.exists():
            raise FileNotFoundError(
                f"Template not found at {template_path}. "
                f"Please ensure templates/terragrunt/s3/terragrunt.hcl exists."
            )

        # Read template content
        with open(template_path, 'r') as f:
            template_content = f.read()

        # Use string.Template for ${identifier} replacement
        # This will replace ${identifier} with the actual value
        # while keeping include.env.locals references intact
        template = Template(template_content)
        rendered = template.substitute(identifier=identifier)

        return rendered

    def render_sqs_terragrunt(self, identifier: str, create_dlq: bool = False, fifo_queue: bool = False) -> str:
        """
        Render SQS Terragrunt template with user-provided configuration.

        The template contains ${identifier}, ${create_dlq}, and ${fifo_queue} placeholders
        which will be replaced with the actual values. All other values (organization, env,
        region, index) are pulled from env.hcl via include blocks and remain as-is.

        Args:
            identifier: Queue identifier/name (e.g., "order-queue", "event-processor")
            create_dlq: Whether to create a dead letter queue (defaults to False)
            fifo_queue: Whether to create a FIFO queue (defaults to False for standard queue)

        Returns:
            str: Rendered terragrunt.hcl content with all parameters filled in

        Raises:
            FileNotFoundError: If template file doesn't exist
            ValueError: If identifier is empty or invalid

        Example:
            >>> service = TemplateService()
            >>> # Standard queue without DLQ
            >>> config = service.render_sqs_terragrunt("order-queue")
            >>> # FIFO queue with DLQ
            >>> config = service.render_sqs_terragrunt("critical-events", create_dlq=True, fifo_queue=True)
        """
        # Validate identifier
        if not identifier or not identifier.strip():
            raise ValueError("Identifier cannot be empty")

        # Clean identifier (remove spaces, lowercase, replace special chars)
        identifier = identifier.strip().lower().replace(" ", "-")

        # Path to SQS template
        template_path = self.templates_dir / "terragrunt" / "sqs" / "terragrunt.hcl"

        # Check if template exists
        if not template_path.exists():
            raise FileNotFoundError(
                f"Template not found at {template_path}. "
                f"Please ensure templates/terragrunt/sqs/terragrunt.hcl exists."
            )

        # Read template content
        with open(template_path, 'r') as f:
            template_content = f.read()

        # Convert Python booleans to HCL booleans (lowercase)
        create_dlq_str = str(create_dlq).lower()
        fifo_queue_str = str(fifo_queue).lower()

        # Use string.Template for variable replacement
        # This will replace ${identifier}, ${create_dlq}, ${fifo_queue}
        # while keeping include.env.locals references intact
        template = Template(template_content)
        rendered = template.substitute(
            identifier=identifier,
            create_dlq=create_dlq_str,
            fifo_queue=fifo_queue_str
        )

        return rendered

    def add_gateway_route(self, api_name: str, method: str, route: str) -> str:
        """
        Format a Kong Gateway route configuration for display.

        This method validates the route parameters and returns a formatted
        message showing the route configuration. The actual template file
        is not modified - this is for display purposes only.

        Validation performed:
        - Route must start with '~/' (Kong pattern requirement)
        - Route regex syntax must be valid
        - HTTP method must be valid (GET, POST, PUT, PATCH, DELETE, OPTIONS, HEAD)

        Args:
            api_name: Name of the Kong API (e.g., "partner-dashboard-api", "falcon-service-api")
            method: HTTP method (GET, POST, PUT, PATCH, DELETE, OPTIONS, HEAD)
            route: Kong route pattern (e.g., "~/api/v1/users$", "~/api/v1/orders/(?<id>[^/]+)$")

        Returns:
            str: Formatted message with route configuration details

        Raises:
            ValueError: If invalid parameters or invalid route format

        Example:
            >>> service = TemplateService()
            >>> result = service.add_gateway_route("partner-dashboard-api", "GET", "~/api/v1/users$")
            >>> # Returns formatted message showing the route configuration
        """
        # Validate inputs
        if not api_name or not api_name.strip():
            raise ValueError("API name cannot be empty")
        if not method or not method.strip():
            raise ValueError("HTTP method cannot be empty")
        if not route or not route.strip():
            raise ValueError("Route pattern cannot be empty")

        # Normalize method to uppercase
        method = method.strip().upper()
        api_name = api_name.strip()
        route = route.strip()

        # Validate HTTP method
        valid_methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"]
        if method not in valid_methods:
            raise ValueError(f"Invalid HTTP method: {method}. Must be one of {valid_methods}")

        # Validate route pattern format
        if not route.startswith("~/"):
            raise ValueError(
                f"Invalid route pattern: '{route}'. "
                f"Kong routes must start with '~/' (e.g., '~/api/v1/users$')"
            )

        # Validate route ends with $ (exact match requirement)
        if not route.endswith("$"):
            raise ValueError(
                f"Invalid route pattern: '{route}'. "
                f"Kong routes must end with '$' for exact matching.\n\n"
                f"Examples:\n"
                f"  - ~/api/v1/users$ (matches /api/v1/users exactly)\n"
                f"  - ~/api/v1/orders$ (matches /api/v1/orders exactly)\n"
                f"  - ~/api/v1/users/(?<id>[^/]+)$ (matches /api/v1/users/123)\n\n"
                f"Without '$', your route would match any path starting with '{route[2:]}' which is usually not desired."
            )

        # Validate route regex syntax (basic check)
        try:
            # Try to compile the route as a regex pattern
            # Remove the ~/ prefix and $ suffix for validation
            test_pattern = route[2:]  # Remove ~/
            if test_pattern.endswith('$'):
                test_pattern = test_pattern[:-1]
            re.compile(test_pattern)
        except re.error:
            raise ValueError(
                f"The route pattern '{route}' seems to be incorrect.\n\n"
                f"Common pattern examples:\n"
                f"  - ~/api/v1/users$\n"
                f"  - ~/api/v1/orders$\n"
                f"  - ~/api/v1/users/(?<id>[^/]+)$\n\n"
                f"Make sure your pattern starts with ~/ and uses valid regex syntax."
            )

        # Format success message to show HCL structure
        return f"""Route configuration:

"{api_name}" = {{
  routes = {{
    "{method}" = ["{route}"]
  }}
}}"""

    def get_available_gateway_apis(self) -> list[str]:
        """
        Get list of available Kong Gateway APIs from the configuration.

        Returns:
            list: List of available API names

        Example:
            ["partner-dashboard-api", "falcon-service-api", "eventbus-service", "omega-api"]
        """
        # Path to gateway template
        template_path = self.templates_dir / "terragrunt" / "gateway" / "terragrunt.hcl"

        if not template_path.exists():
            return []

        # Read template content
        with open(template_path, 'r') as f:
            content = f.read()

        # Find kong_configs block
        kong_configs_pattern = r'kong_configs\s*=\s*\{'
        kong_configs_match = re.search(kong_configs_pattern, content)

        if not kong_configs_match:
            return []

        # Extract all API names
        kong_configs_start = kong_configs_match.end()
        api_names_pattern = r'^\s{4}"([^"]+)"\s*=\s*\{'
        available_apis = re.findall(api_names_pattern, content[kong_configs_start:], re.MULTILINE)

        return available_apis

    def get_available_templates(self) -> dict:
        """
        Get list of available templates.

        Returns:
            dict: Available templates by resource type

        Example:
            {
                "s3": ["terragrunt.hcl"],
                "ec2": ["terragrunt.hcl"] (future)
            }
        """
        available = {}

        # Check for S3 template
        s3_template = self.templates_dir / "terragrunt" / "s3" / "terragrunt.hcl"
        if s3_template.exists():
            available["s3"] = ["terragrunt.hcl"]

        return available
