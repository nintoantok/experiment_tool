"""
Terragrunt Management Service

Service layer for committing terragrunt configuration files to GitHub repositories.
"""

from typing import Dict, Any, Optional
import logging
import re
import os
import tempfile
import subprocess
from urllib.parse import urlparse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.integrations.github_integration import GitHubIntegration
from app.domain.validators.github_rules import GitHubValidator, GitHubValidationError
from app.domain.validators.kong_route_validator import KongRouteValidator, KongRouteValidationError
from app.repository.kong_route_configs_repository import KongRouteConfigsRepository
from app.repository.gitops_workflow_detail_repository import GitopsWorkflowDetailRepository
from app.repository.infrastructure_mst_repository import InfrastructureMstRepository
from app.repository.infrastructuretype_ref_repository import InfrastructureTypeRefRepository
from app.repository.resource_group_mst_repository import ResourceGroupMstRepository
from app.repository.chat_info_repository import ChatInfoRepository
from app.repository.chat_message_repository import ChatMessageRepository
from app.domain.factories.kong_route_config_factory import make_kong_route_config
from app.domain.factories.gitops_workflow_detail_factory import make_gitops_workflow_detail
from app.domain.factories.infrastructure_mst_factory import make_infrastructure_mst_s3, make_infrastructure_mst_sqs
from app.core.enum import DeploymentStatusEnum, InfraVendorEnum, EnvironmentEnum

logger = logging.getLogger(__name__)


class TerragruntMgmtService:
    """
    Service layer for Terragrunt configuration management.
    Handles business logic for committing terragrunt files to GitHub.

    For Kong Gateway routes, requires database session to persist route configs
    following the database-first pattern (prevents orphan records).
    """

    def __init__(self, session: Optional[AsyncSession] = None):
        """
        Initialize Terragrunt service with settings from environment.

        Args:
            session: Optional database session for Kong route tracking.
                     Required when using gateway resource type with PR workflow.
        """
        self.github_token = settings.github_token
        self.github_base_url = settings.github_base_url
        self.session = session

        # Initialize repositories if session provided
        if session:
            self.kong_route_repository = KongRouteConfigsRepository(session)
            self.gitops_workflow_repository = GitopsWorkflowDetailRepository(session)
            self.infrastructure_repository = InfrastructureMstRepository(session)
            self.infrastructuretype_ref_repository = InfrastructureTypeRefRepository(session)
            self.resource_group_repository = ResourceGroupMstRepository(session)
            self.chat_info_repository = ChatInfoRepository(session)
            self.chat_message_repository = ChatMessageRepository(session)
        else:
            self.kong_route_repository = None
            self.gitops_workflow_repository = None
            self.infrastructure_repository = None
            self.infrastructuretype_ref_repository = None
            self.resource_group_repository = None
            self.chat_info_repository = None
            self.chat_message_repository = None

    @staticmethod
    def _normalize_environment_for_path(environment: str) -> str:
        """
        Normalize environment name for folder paths.
        Converts 'staging' to 'stage' for consistency.

        Args:
            environment: Environment name (dev, staging, prod, etc.)

        Returns:
            Normalized environment name
        """
        env_lower = environment.strip().lower()
        # Map staging to stage for folder naming
        if env_lower == 'staging':
            return 'stage'
        return env_lower

    @staticmethod
    def _normalize_region_for_path(region: str) -> str:
        """
        Normalize region name for folder paths.
        Strips cloud provider prefix (aws-, azure-, gcp-) from region names.

        Args:
            region: Region name (e.g., 'aws-ap-south-1', 'ap-south-1')

        Returns:
            Normalized region name without cloud provider prefix

        Examples:
            'aws-ap-south-1' -> 'ap-south-1'
            'azure-eastus' -> 'eastus'
            'gcp-us-central1' -> 'us-central1'
            'ap-south-1' -> 'ap-south-1' (unchanged)
        """
        region_lower = region.strip().lower()

        # Strip cloud provider prefixes
        for prefix in ['aws-', 'azure-', 'gcp-']:
            if region_lower.startswith(prefix):
                return region_lower[len(prefix):]

        return region_lower

    def _extract_monitor_blocks(self, content: str) -> list:
        """
        Extract monitor blocks from HCL content while respecting quoted strings.

        This properly handles braces inside quoted strings (like Datadog queries)
        which contain {...} patterns that should not be treated as HCL blocks.
        Preserves leading indentation for each block.     
        Args:
            content: String content containing monitor blocks

        Returns:
            List of monitor block strings with preserved indentation
        """
        blocks = []
        i = 0

        while i < len(content):
            # Skip commas and newlines, but track where indentation starts
            while i < len(content) and content[i] in ',\n\r':
                i += 1

            if i >= len(content):
                break

            # Capture leading whitespace (indentation) for this line
            indent_start = i
            while i < len(content) and content[i] in ' \t':
                i += 1

            if i >= len(content):
                break

            # Look for opening brace
            if content[i] == '{':
                brace_depth = 0
                in_string = False
                escape_next = False

                # Scan through content tracking braces and strings
                while i < len(content):
                    char = content[i]

                    if escape_next:
                        escape_next = False
                        i += 1
                        continue

                    if char == '\\':
                        escape_next = True
                        i += 1
                        continue

                    if char == '"' and not in_string:
                        in_string = True
                        i += 1
                        continue

                    if char == '"' and in_string:
                        in_string = False
                        i += 1
                        continue

                    # Only count braces outside of strings
                    if not in_string:
                        if char == '{':
                            brace_depth += 1
                        elif char == '}':
                            brace_depth -= 1
                            if brace_depth == 0:
                                # Found matching closing brace - extract from indent_start to preserve indentation
                                block = content[indent_start:i+1]
                                blocks.append(block)
                                i += 1
                                break

                    i += 1
            else:
                i += 1

        return blocks

    def _extract_monitors_list_content(self, hcl_content: str) -> str:
        """
        Extract the content inside monitors = [...] properly counting brackets.

        Args:
            hcl_content: Full HCL file content

        Returns:
            Content inside the monitors array, or empty string if not found
        """
        # Find "monitors = ["
        monitors_start = hcl_content.find('monitors')
        if monitors_start == -1:
            return ""

        # Find the opening bracket
        bracket_start = hcl_content.find('[', monitors_start)
        if bracket_start == -1:
            return ""

        # Count brackets to find matching closing bracket
        bracket_depth = 0
        in_string = False
        escape_next = False
        i = bracket_start

        while i < len(hcl_content):
            char = hcl_content[i]

            if escape_next:
                escape_next = False
                i += 1
                continue

            if char == '\\':
                escape_next = True
                i += 1
                continue

            if char == '"' and not in_string:
                in_string = True
                i += 1
                continue

            if char == '"' and in_string:
                in_string = False
                i += 1
                continue

            # Only count brackets outside of strings
            if not in_string:
                if char == '[':
                    bracket_depth += 1
                elif char == ']':
                    bracket_depth -= 1
                    if bracket_depth == 0:
                        # Found matching closing bracket
                        return hcl_content[bracket_start + 1:i].strip()

            i += 1

        return ""

    def _check_route_exists_in_hcl_content(
        self,
        content: str,
        api_name: str,
        method: str,
        route: str
    ) -> bool:
        """
        Check if a route already exists in the HCL file's method array for a specific API.

        Args:
            content: Full HCL file content
            api_name: API service name (e.g., "partner-dashboard-api")
            method: HTTP method (e.g., "GET", "POST")
            route: Kong route pattern (e.g., "~/api/v1/users$")

        Returns:
            True if route exists in the specified API's method array, False otherwise

        Example:
            If "user-api" has GET = ["~/api/v1/users$"], then:
            - check("user-api", "GET", "~/api/v1/users$") → True (duplicate)
            - check("user-api", "POST", "~/api/v1/users$") → False (different method, allowed)
            - check("product-api", "GET", "~/api/v1/users$") → False (different API, allowed)
        """
        try:
            # Step 1: Find the API block
            api_pattern = f'"{api_name}"'
            api_start = content.find(api_pattern)
            if api_start == -1:
                # API doesn't exist in content - route cannot be duplicate
                return False

            # Step 2: Find routes = { within the API block
            routes_search_start = content.find('{', api_start)
            routes_pattern = 'routes'
            routes_start = content.find(routes_pattern, routes_search_start)

            if routes_start == -1:
                # Routes section doesn't exist - route cannot be duplicate
                return False

            # Find the opening { for routes
            routes_brace_start = content.find('{', routes_start)

            # Step 3: Find the method array within routes
            method_pattern = f'"{method}"'
            method_start = content.find(method_pattern, routes_brace_start)

            if method_start == -1:
                # Method doesn't exist - route cannot be duplicate
                return False

            # Step 4: Find the array opening [ for this method
            array_start = content.find('[', method_start)
            if array_start == -1:
                return False

            # Step 5: Find the matching closing ] for this array
            bracket_depth = 0
            i = array_start
            array_end = -1
            in_string = False
            escape_next = False

            while i < len(content):
                char = content[i]

                # Handle escape sequences
                if escape_next:
                    escape_next = False
                    i += 1
                    continue

                if char == '\\':
                    escape_next = True
                    i += 1
                    continue

                # Handle string literals
                if char == '"' and not in_string:
                    in_string = True
                    i += 1
                    continue

                if char == '"' and in_string:
                    in_string = False
                    i += 1
                    continue

                # Only count brackets outside of strings
                if not in_string:
                    if char == '[':
                        bracket_depth += 1
                    elif char == ']':
                        bracket_depth -= 1
                        if bracket_depth == 0:
                            array_end = i
                            break

                i += 1

            if array_end == -1:
                return False

            # Step 6: Extract array content and check if route exists
            array_content = content[array_start + 1:array_end].strip()
            route_pattern = f'"{route}"'

            # Route exists if the exact pattern is found in the array content
            return route_pattern in array_content

        except Exception as e:
            # If parsing fails, log and return False (assume no duplicate)
            logger.warning(f"Failed to parse HCL content for duplicate check: {str(e)}")
            return False

    def _add_route_to_method_array(
        self,
        content: str,
        api_name: str,
        method: str,
        route: str
    ) -> str:
        """
        Add a route to the bottom of a method's array in gateway kong_configs.

        Args:
            content: Full HCL file content
            api_name: API service name (e.g., "partner-dashboard-api")
            method: HTTP method (e.g., "GET", "POST")
            route: Kong route pattern (e.g., "~/api/v1/users$")

        Returns:
            Modified content with route added to the method array

        Example:
            Before: "GET" = ["~/api/v1/users$"]
            After:  "GET" = ["~/api/v1/users$", "~/api/v1/products$"]
        """
        # Step 1: Find the API block
        api_pattern = f'"{api_name}"'
        api_start = content.find(api_pattern)
        if api_start == -1:
            raise ValueError(f"API '{api_name}' not found in content")

        # Step 2: Find routes = { within the API block
        # Start searching after the API name
        routes_search_start = content.find('{', api_start)
        routes_pattern = 'routes'
        routes_start = content.find(routes_pattern, routes_search_start)

        if routes_start == -1:
            raise ValueError(f"routes section not found for API '{api_name}'")

        # Find the opening { for routes
        routes_brace_start = content.find('{', routes_start)

        # Step 3: Find the method array within routes
        method_pattern = f'"{method}"'
        method_start = content.find(method_pattern, routes_brace_start)

        # If method doesn't exist, we need to add it
        # For now, let's handle the case where method exists
        if method_start == -1:
            # Method doesn't exist - need to create it
            # Find the closing } of routes map and add before it
            raise ValueError(f"Method '{method}' not found in routes for API '{api_name}'. Creating new methods is not yet supported.")

        # Step 4: Find the array opening [ for this method
        array_start = content.find('[', method_start)
        if array_start == -1:
            raise ValueError(f"Array not found for method '{method}'")

        # Step 5: Find the matching closing ] for this array
        # Need to handle nested brackets
        bracket_depth = 0
        i = array_start
        array_end = -1
        in_string = False
        escape_next = False

        while i < len(content):
            char = content[i]

            # Handle escape sequences
            if escape_next:
                escape_next = False
                i += 1
                continue

            if char == '\\':
                escape_next = True
                i += 1
                continue

            # Handle string literals
            if char == '"' and not in_string:
                in_string = True
                i += 1
                continue

            if char == '"' and in_string:
                in_string = False
                i += 1
                continue

            # Only count brackets outside of strings
            if not in_string:
                if char == '[':
                    bracket_depth += 1
                elif char == ']':
                    bracket_depth -= 1
                    if bracket_depth == 0:
                        array_end = i
                        break

            i += 1

        if array_end == -1:
            raise ValueError(f"Could not find closing ] for method '{method}' array")

        # Step 6: Extract current array content
        array_content = content[array_start + 1:array_end].strip()

        # Step 7: Check if route already exists (idempotent check)
        route_pattern = f'"{route}"'
        if route_pattern in array_content:
            logger.info(f"Route '{route}' already exists in {api_name}.{method} - no changes needed")
            print(f"\n✅ Route already exists - no changes needed\n")
            return content

        # Step 8: Add the new route at the end
        # Determine if we need a comma (if array is not empty)
        needs_comma = len(array_content.strip()) > 0

        # Insert the new route before the closing ]
        if needs_comma:
            new_route_entry = f', "{route}"'
        else:
            new_route_entry = f'"{route}"'

        # Build the modified content
        modified_content = (
            content[:array_end] +
            new_route_entry +
            content[array_end:]
        )

        logger.info(f"Successfully added route '{route}' to {api_name}.{method}")
        print(f"\n✅ Added route to {method} array\n")

        return modified_content

    def _ensure_create_alarms(self, hcl_content: str) -> str:
        """
        Ensure create_alarms is present and set to false in the inputs block.

        Args:
            hcl_content: Full HCL file content

        Returns:
            Modified HCL content with create_alarms = false
        """
        # Check if create_alarms exists
        create_alarms_pattern = r'create_alarms\s*=\s*(true|false)'
        match = re.search(create_alarms_pattern, hcl_content)

        if match:
            # Exists - check if it's true and update to false
            if match.group(1) == 'true':
                logger.info("Found create_alarms = true, updating to false")
                hcl_content = re.sub(
                    r'create_alarms\s*=\s*true',
                    'create_alarms = false',
                    hcl_content
                )
        else:
            # Doesn't exist - add it before monitors list
            logger.info("create_alarms not found, adding it")

            # Find the monitors = [ line and add create_alarms before it
            monitors_line_pattern = r'(\s*)(monitors\s*=\s*\[)'
            match = re.search(monitors_line_pattern, hcl_content)

            if match:
                indent = match.group(1)
                # Insert create_alarms before monitors
                hcl_content = re.sub(
                    monitors_line_pattern,
                    f'{indent}create_alarms = false\n\n{indent}monitors = [',
                    hcl_content,
                    count=1
                )
            else:
                # Fallback: add at end of inputs block if monitors not found
                # Find closing brace of inputs
                inputs_pattern = r'(inputs\s*=\s*\{)(.*?)(\n\})'
                match = re.search(inputs_pattern, hcl_content, re.DOTALL)
                if match:
                    inputs_start = match.group(1)
                    inputs_content = match.group(2)
                    inputs_end = match.group(3)
                    hcl_content = hcl_content.replace(
                        match.group(0),
                        f"{inputs_start}{inputs_content}\n\n  create_alarms = false{inputs_end}"
                    )

        return hcl_content

    def _get_region_for_environment(self, environment: str) -> str:
        """
        Determine AWS region based on environment.
        Region mappings are configured via environment variables:
        - INFRA_REGION_DEV (default: ap-south-1)
        - INFRA_REGION_STAGING (default: ap-south-1)
        - INFRA_REGION_PROD (default: us-west-2)

        Args:
            environment: Environment name (dev, staging, prod, etc.)

        Returns:
            AWS region code from settings
        """
        env_lower = environment.strip().lower()

        # Map environments to regions from settings
        if env_lower == "dev":
            return settings.infra_region_dev
        elif env_lower == "staging":
            return settings.infra_region_staging
        elif env_lower == "prod":
            return settings.infra_region_prod
        else:
            # Default to dev region for unknown environments
            return settings.infra_region_dev

    async def _get_infrastructuretype_ref_code(
        self,
        vendor: InfraVendorEnum,
        resource_type: str
    ) -> str:
        """
        Get infrastructure type reference code for a given vendor and resource type.

        Args:
            vendor: Infrastructure vendor enum (AWS, AZURE, GCP)
            resource_type: Resource type (e.g., "s3", "ec2", "rds")

        Returns:
            Infrastructure type ref code (e.g., "s3_infrastructuretype_ref")

        Raises:
            GitHubValidationError: If infrastructure type not found

        Example:
            code = await self._get_infrastructuretype_ref_code(
                vendor=InfraVendorEnum.AWS,
                resource_type="s3"
            )
            # Returns: "s3_infrastructuretype_ref"
        """
        if not self.infrastructuretype_ref_repository:
            raise GitHubValidationError([
                "Infrastructure type repository not initialized. Database session required."
            ])

        # Get all infrastructure types for this vendor
        infra_types = await self.infrastructuretype_ref_repository.get_by_vendor(vendor)

        # Find matching resource type
        # Match by name containing resource_type (case-insensitive)
        resource_type_lower = resource_type.lower()
        for infra_type in infra_types:
            if resource_type_lower in infra_type.name.lower() or resource_type_lower in infra_type.code.lower():
                return infra_type.code

        # If not found, raise error
        raise GitHubValidationError([
            f"Infrastructure type '{resource_type}' not found for vendor '{vendor.value}'. "
            "Please ensure the infrastructure type is configured in the database."
        ])

    def _extract_identifier_from_hcl(self, terragrunt_content: str) -> str:
        """
        Extract identifier or service name from terragrunt HCL content.
        Looks for 'identifier' or 'service' field in the HCL content.

        Args:
            terragrunt_content: Terragrunt HCL file content

        Returns:
            Identifier/service name from HCL content

        Raises:
            GitHubValidationError: If identifier/service not found in HCL
        """
        # Pattern to match identifier = "value" or service = "value"
        identifier_pattern = r'(?:identifier|service)\s*=\s*["\']([^"\']+)["\']'

        match = re.search(identifier_pattern, terragrunt_content)

        if not match:
            raise GitHubValidationError([
                "Could not find 'identifier' or 'service' field in terragrunt HCL content. "
                "Please ensure the HCL contains either 'identifier = \"value\"' or 'service = \"value\"'"
            ])

        return match.group(1).strip()

    def _extract_value_from_hcl(self, terragrunt_content: str, field_name: str, nested: bool = False) -> str:
        """
        Extract a field value from terragrunt HCL content.

        Args:
            terragrunt_content: Terragrunt HCL file content
            field_name: Field name to extract (e.g., 'name', 'type', 'query')
            nested: If True, search within nested blocks (e.g., monitor_thresholds.critical)

        Returns:
            Field value from HCL content

        Raises:
            ValueError: If field not found in HCL
        """
        if nested:
            # For nested values like critical in monitor_thresholds
            pattern = rf'{field_name}\s*=\s*([^\s,\n}}]+)'
        else:
            # For string values: field = "value" or field = """value"""
            pattern = rf'{field_name}\s*=\s*(?:"""([^"]*?)"""|"([^"]+)"|(\S+))'

        match = re.search(pattern, terragrunt_content, re.DOTALL)

        if not match:
            return ""

        # Return the first non-None group
        for group in match.groups():
            if group is not None:
                return group.strip()

        return ""

    def _extract_tag_value(self, terragrunt_content: str, tag_key: str) -> str:
        """
        Extract a tag value from tags array in HCL content.

        Args:
            terragrunt_content: Terragrunt HCL file content
            tag_key: Tag key to extract (e.g., 'severity', 'resource_kind')

        Returns:
            Tag value from HCL content
        """
        # Pattern to match "tag_key:value" in tags array
        pattern = rf'"{tag_key}:([^"]+)"'

        match = re.search(pattern, terragrunt_content)

        if not match:
            return ""

        return match.group(1).strip()

    def _extract_value_from_hcl(self, terragrunt_content: str, field_name: str, nested: bool = False) -> str:
        """
        Extract a field value from terragrunt HCL content.

        Args:
            terragrunt_content: Terragrunt HCL file content
            field_name: Field name to extract (e.g., 'name', 'type', 'query')
            nested: If True, search within nested blocks (e.g., monitor_thresholds.critical)

        Returns:
            Field value from HCL content

        Raises:
            ValueError: If field not found in HCL
        """
        if nested:
            # For nested values like critical in monitor_thresholds
            pattern = rf'{field_name}\s*=\s*([^\s,\n}}]+)'
        else:
            # For string values: field = "value" or field = """value"""
            pattern = rf'{field_name}\s*=\s*(?:"""([^"]*?)"""|"([^"]+)"|(\S+))'

        match = re.search(pattern, terragrunt_content, re.DOTALL)

        if not match:
            return ""

        # Return the first non-None group
        for group in match.groups():
            if group is not None:
                return group.strip()

        return ""

    def _extract_tag_value(self, terragrunt_content: str, tag_key: str) -> str:
        """
        Extract a tag value from tags array in HCL content.

        Args:
            terragrunt_content: Terragrunt HCL file content
            tag_key: Tag key to extract (e.g., 'severity', 'resource_kind')

        Returns:
            Tag value from HCL content
        """
        # Pattern to match "tag_key:value" in tags array
        pattern = rf'"{tag_key}:([^"]+)"'

        match = re.search(pattern, terragrunt_content)

        if not match:
            return ""

        return match.group(1).strip()

    def _fix_source_path(self, terragrunt_content: str, resource_type: str) -> str:
        """
        Fix the source path in terragrunt HCL to use the correct number of parent directory references.

        Folder structures (both require 8 levels to reach root):
        - AWS: tenant/{tenant}/{env}/{version}/{region}/aws/{resource_type}/{identifier}/terragrunt.hcl (8 levels)
        - Datadog: tenant/{tenant}/{env}/{version}/datadog/monitor/{resource_type_ref}/{identifier}/terragrunt.hcl (8 levels)

        Args:
            terragrunt_content: Original HCL content
            resource_type: Resource type (e.g., s3-bucket, sqs, datadog/monitor)

        Returns:
            HCL content with corrected source path
        """
        # Pattern to match source = "path/to/layers/..."
        # Captures the layers path after any number of ../
        source_pattern = r'(source\s*=\s*["\'])(?:\.\.\/)*(\/?layers\/[^"\']+)(["\'])'

        # Determine the correct resource folder name in layers
        # Map resource_type to the actual folder name in layers/aws/ or layers/datadog/
        resource_mapping = {
            's3': 's3_bucket',
            's3-bucket': 's3_bucket',
            's3_bucket': 's3_bucket',
            'sqs': 'queue',
            'queue': 'queue',
            'datadog-monitor': 'monitor',
            'datadog/monitor': 'monitor',
        }

        # Get the actual layer folder name
        layer_folder = resource_mapping.get(resource_type.lower().replace('-', '_'), resource_type)

        # Determine the provider (aws or datadog)
        provider = 'datadog' if 'datadog' in resource_type.lower() else 'aws'

        # Both AWS and Datadog need 8 levels to reach root from terragrunt.hcl
        # AWS: tenant/{tenant}/{env}/{version}/{region}/aws/{resource}/{identifier}/terragrunt.hcl (8 levels)
        # Datadog: tenant/{tenant}/{env}/{version}/datadog/monitor/{resource_type_ref}/{identifier}/terragrunt.hcl (8 levels)
        correct_path = f'../../../../../../../../layers/{provider}/{layer_folder}'

        # Replace with the correct path
        fixed_content = re.sub(
            source_pattern,
            rf'\g<1>{correct_path}\g<3>',
            terragrunt_content
        )

        if fixed_content != terragrunt_content:
            logger.info(f"Fixed source path in terragrunt HCL to: {correct_path}")

        return fixed_content

    def _run_terragrunt_plan(self, directory: str) -> Dict[str, Any]:
        """
        Run terragrunt plan in the specified directory to preview changes.

        Args:
            directory: Directory containing terragrunt.hcl file

        Returns:
            Dict with success status and plan output

        Raises:
            Exception: If terragrunt plan fails
        """
        try:
            logger.info(f"Running terragrunt plan in {directory}")

            # Build environment with Datadog credentials
            parsed_url = urlparse(settings.datadog_base_url)
            datadog_api_url = f"{parsed_url.scheme}://{parsed_url.netloc}/"

            env_vars = {
                **os.environ,
                "TF_INPUT": "false",
                "DATADOG_API_KEY": settings.datadog_api_key,
                "DATADOG_APP_KEY": settings.datadog_app_key,
                "DATADOG_API_URL": datadog_api_url,
            }

            result = subprocess.run(
                ["terragrunt", "plan"],
                cwd=directory,
                capture_output=True,
                text=True,
                timeout=300,  # 5 minute timeout
                env=env_vars
            )

            if result.returncode != 0:
                logger.error(f"Terragrunt plan failed: {result.stderr}")
                raise Exception(f"Terragrunt plan failed with exit code {result.returncode}: {result.stderr}")

            logger.info(f"Terragrunt plan successful")

            return {
                "success": True,
                "output": result.stdout,
                "message": "Terragrunt plan completed successfully"
            }

        except subprocess.TimeoutExpired:
            logger.error("Terragrunt plan timed out after 5 minutes")
            raise Exception("Terragrunt plan timed out after 5 minutes")
        except FileNotFoundError:
            logger.error("Terragrunt command not found")
            raise Exception("Terragrunt command not found. Please ensure terragrunt is installed and in PATH")

    def _run_terragrunt_apply(self, directory: str) -> Dict[str, Any]:
        """
        Run terragrunt apply --auto-approve in the specified directory.

        Args:
            directory: Directory containing terragrunt.hcl file

        Returns:
            Dict with success status and output

        Raises:
            Exception: If terragrunt apply fails
        """
        try:
            logger.info(f"Running terragrunt apply in {directory}")

            # Build environment with Datadog credentials
            # Extract base URL from DATADOG_BASE_URL (remove /api/v1/monitor if present)
            parsed_url = urlparse(settings.datadog_base_url)
            datadog_api_url = f"{parsed_url.scheme}://{parsed_url.netloc}/"

            env_vars = {
                **os.environ,
                "TF_INPUT": "false",  # Disable all interactive prompts
                "DATADOG_API_KEY": settings.datadog_api_key,
                "DATADOG_APP_KEY": settings.datadog_app_key,
                "DATADOG_API_URL": datadog_api_url,  # Base URL for Terraform provider
            }

            result = subprocess.run(
                ["terragrunt", "apply", "--auto-approve"],
                cwd=directory,
                capture_output=True,
                text=True,
                timeout=600,  # 10 minute timeout
                env=env_vars
            )

            if result.returncode != 0:
                logger.error(f"Terragrunt apply failed: {result.stderr}")
                raise Exception(f"Terragrunt apply failed with exit code {result.returncode}: {result.stderr}")

            logger.info(f"Terragrunt apply successful: {result.stdout}")

            return {
                "success": True,
                "output": result.stdout,
                "message": "Terragrunt apply completed successfully"
            }

        except subprocess.TimeoutExpired:
            logger.error("Terragrunt apply timed out after 10 minutes")
            raise Exception("Terragrunt apply timed out after 10 minutes")
        except FileNotFoundError:
            logger.error("Terragrunt command not found. Please ensure terragrunt is installed")
            raise Exception("Terragrunt command not found. Please ensure terragrunt is installed and in PATH")

    def _import_existing_resource(self, directory: str, resource_address: str, resource_id: str) -> None:
        """
        Import an existing resource into Terraform state using terragrunt import.

        Args:
            directory: Directory containing terragrunt.hcl file
            resource_address: Terraform resource address (e.g., "datadog_monitor.this")
            resource_id: The ID of the existing resource to import

        Raises:
            Exception: If terragrunt import fails
        """
        try:
            logger.info(f"Importing resource {resource_address} with ID {resource_id} in {directory}")

            # Build environment with Datadog credentials
            parsed_url = urlparse(settings.datadog_base_url)
            datadog_api_url = f"{parsed_url.scheme}://{parsed_url.netloc}/"

            env_vars = {
                **os.environ,
                "TF_INPUT": "false",
                "DATADOG_API_KEY": settings.datadog_api_key,
                "DATADOG_APP_KEY": settings.datadog_app_key,
                "DATADOG_API_URL": datadog_api_url,
            }

            result = subprocess.run(
                ["terragrunt", "import", resource_address, resource_id],
                cwd=directory,
                capture_output=True,
                text=True,
                timeout=120,  # 2 minute timeout for import
                env=env_vars
            )

            if result.returncode != 0:
                # Check if error is because resource already imported
                if "already managed" in result.stderr.lower() or "already exists" in result.stderr.lower():
                    logger.warning(f"Resource {resource_address} already imported in state")
                    print(f"\n⚠️  Resource already in state, skipping import\n")
                    return

                logger.error(f"Terragrunt import failed: {result.stderr}")
                raise Exception(f"Terragrunt import failed with exit code {result.returncode}: {result.stderr}")

            logger.info(f"Terragrunt import successful: {result.stdout}")
            print(f"\n✅ Successfully imported monitor into Terraform state\n")

        except subprocess.TimeoutExpired:
            logger.error("Terragrunt import timed out after 2 minutes")
            raise Exception("Terragrunt import timed out after 2 minutes")
        except FileNotFoundError:
            logger.error("Terragrunt command not found")
            raise Exception("Terragrunt command not found. Please ensure terragrunt is installed and in PATH")

    def _extract_terraform_outputs(self, directory: str) -> Dict[str, Any]:
        """
        Extract Terraform outputs from state after apply.
        Used to retrieve resource IDs (e.g., Datadog monitor ID).

        Args:
            directory: Directory containing terragrunt.hcl file

        Returns:
            Dict containing Terraform outputs (e.g., {"monitor_id": "12345"})

        Raises:
            Exception: If terragrunt output command fails
        """
        try:
            import json

            logger.info(f"Extracting Terraform outputs from {directory}")

            result = subprocess.run(
                ["terragrunt", "output", "-json"],
                cwd=directory,
                capture_output=True,
                text=True,
                timeout=30
            )

            if result.returncode != 0:
                logger.warning(f"Could not extract Terraform outputs: {result.stderr}")
                return {}

            # Parse JSON output
            outputs_raw = json.loads(result.stdout)

            # Extract values from Terraform output format
            # Terraform outputs are in format: {"output_name": {"value": "actual_value"}}
            outputs = {}
            for key, value_obj in outputs_raw.items():
                if isinstance(value_obj, dict) and "value" in value_obj:
                    outputs[key] = value_obj["value"]
                else:
                    outputs[key] = value_obj

            logger.info(f"Extracted Terraform outputs: {list(outputs.keys())}")
            return outputs

        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse Terraform outputs JSON: {str(e)}")
            return {}
        except subprocess.TimeoutExpired:
            logger.error("Terragrunt output command timed out")
            return {}
        except Exception as e:
            logger.error(f"Error extracting Terraform outputs: {str(e)}")
            return {}

    async def _build_enhanced_duplicate_error(
        self,
        existing_route,
        method: str,
        route: str,
        api_name: str
    ) -> str:
        """
        Build enhanced error message with deployment context for duplicate routes.

        Args:
            existing_route: Existing KongRouteConfigModel
            method: HTTP method
            route: Route path
            api_name: API name

        Returns:
            Formatted error message with deployment status and PR details

        Example:
            error_msg = await self._build_enhanced_duplicate_error(
                existing_route=route_model,
                method="GET",
                route="~/api/v1/users$",
                api_name="user_api"
            )
        """
        error_msg = (
            f"Route already exists: {method.upper()} {route} for API '{api_name}'. "
            f"Route code: {existing_route.code}.\n"
        )

        # Add status-specific context
        if existing_route.creation_status == DeploymentStatusEnum.PR_CREATED:
            # Fetch GitOps workflow details for PR info
            if existing_route.gitops_workflow_id and self.gitops_workflow_repository:
                try:
                    workflow = await self.gitops_workflow_repository.get_by_id(
                        existing_route.gitops_workflow_id
                    )
                    if workflow:
                        error_msg += (
                            f"Status: PR Created - A pull request is already open for this route.\n"
                            f"PR: #{workflow.pr_number} ({workflow.pr_url})\n"
                            f"Branch: {workflow.git_branch}\n\n"
                            f"Please review the existing PR or contact your administrator "
                            f"if you need to modify the route configuration."
                        )
                    else:
                        error_msg += (
                            f"Status: PR Created - A pull request is open for this route.\n\n"
                            f"Please check with your administrator for the PR details."
                        )
                except Exception as e:
                    logger.error(f"Failed to fetch workflow details: {e}")
                    error_msg += (
                        f"Status: {existing_route.creation_status.value}\n\n"
                        f"A pull request is open for this route. "
                        f"Please contact your administrator."
                    )
            else:
                error_msg += (
                    f"Status: {existing_route.creation_status.value}\n\n"
                    f"A pull request is open for this route. "
                    f"Please contact your administrator."
                )

        elif existing_route.creation_status == DeploymentStatusEnum.ACTIVE:
            error_msg += (
                f"Status: Active - This route is already deployed and active.\n\n"
                f"To modify this route, please contact your administrator."
            )

        elif existing_route.creation_status == DeploymentStatusEnum.FAILED:
            error_msg += (
                f"Status: Failed - Previous deployment attempt failed.\n\n"
                f"You may need to delete the failed route configuration before retrying, "
                f"or contact your administrator."
            )

        elif existing_route.creation_status == DeploymentStatusEnum.INITIATED:
            error_msg += (
                f"Status: Initiated - Deployment is in progress.\n\n"
                f"Please wait for the current deployment to complete, "
                f"or contact your administrator."
            )

        else:
            # Other statuses (PR_OPEN, PR_APPROVED, etc.)
            error_msg += (
                f"Status: {existing_route.creation_status.value}\n\n"
                f"This route is in the deployment pipeline. "
                f"Please contact your administrator for details."
            )

        # Add general note
        error_msg += (
            "\n\nNote: Same route path with different HTTP methods or "
            "different APIs is allowed."
        )

        return error_msg

    async def _insert_pr_message_to_chat(
        self,
        tenant_code: str,
        user_code: str,
        pr_url: str,
        pr_number: int,
        identifier: str,
        resource_type: str,
        infra_vendor: Optional[str],
        product_code: Optional[str],
        resource_group_code: Optional[str],
        service_code: Optional[str],
        environment: str
    ) -> None:
        """
        Insert PR URL message to chat after successful PR creation (non-fatal).

        This is a business logic method that:
        1. Generates chat_info_code from context
        2. Checks if chat session exists
        3. Inserts agent message with PR details
        4. Commits the message

        Args:
            tenant_code: Tenant code from JWT
            user_code: User code from JWT (user_mst_code)
            pr_url: Pull request URL
            pr_number: Pull request number
            identifier: Resource identifier
            resource_type: Resource type (s3, sqs, gateway, etc.)
            infra_vendor: Infrastructure vendor (aws/gcp/azure/on_prem)
            product_code: Application/product code
            resource_group_code: Resource group code (optional)
            service_code: Service code (optional)
            environment: Environment (dev/staging/prod)

        Note:
            This method is non-fatal. Exceptions are caught and logged,
            but not re-raised, ensuring PR creation succeeds even if
            chat insertion fails.
        """
        try:
            # Skip if chat repositories not initialized
            if not self.session or not self.chat_info_repository or not self.chat_message_repository:
                logger.info("Skipping chat message insertion: chat repositories not initialized")
                return

            # Skip if infra_vendor not provided (required for chat_info_code generation)
            if not infra_vendor:
                logger.info("Skipping chat message insertion: infra_vendor not provided")
                return

            # Convert environment string to enum
            environment_enum = None
            if environment:
                try:
                    environment_enum = EnvironmentEnum(environment.lower())
                except ValueError:
                    logger.warning(f"Invalid environment '{environment}' for chat context - using None")

            # Convert infra_vendor string to enum
            infra_vendor_enum = None
            try:
                infra_vendor_enum = InfraVendorEnum(infra_vendor.lower())
            except ValueError:
                logger.warning(f"Invalid infra_vendor '{infra_vendor}' for chat context - skipping chat insertion")
                return

            # Generate chat_info_code using same logic as chat endpoint
            chat_info_code = self.chat_info_repository._generate_chat_code(
                tenants_mst_code=tenant_code,
                user_mst_code=user_code,
                infra_vendor_enum=infra_vendor_enum,
                applications_mst_code=product_code,
                resource_group_mst_code=resource_group_code,
                services_mst_code=service_code,
                environment_enum=environment_enum
            )

            logger.info(f"Generated chat_info_code: {chat_info_code}")

            # Check if chat session exists
            chat_info = await self.chat_info_repository.get_by_code(chat_info_code)

            if not chat_info:
                logger.info(f"Chat session {chat_info_code} not found - skipping PR message insertion")
                return

            # Build PR message
            message = (
                f"Pull Request Created Successfully!\n\n"
                f"A pull request has been created for your {resource_type} resource '{identifier}'.\n\n"
                f"PR #{pr_number}: {pr_url}\n\n"
                f"The infrastructure changes will be applied after the PR is reviewed and merged."
            )

            # Insert message with agent role
            await self.chat_message_repository.create_message(
                chat_info_code=chat_info_code,
                role="agent",
                message=message
            )

            # Commit the message insertion
            await self.session.commit()

            logger.info(f"✅ PR message inserted to chat {chat_info_code}")
            logger.info(f"   PR: {pr_url}")
            logger.info(f"   Resource: {resource_type}/{identifier}")

        except Exception as e:
            # Non-fatal: Log error but don't raise exception
            logger.error(f"Failed to insert PR message to chat (non-fatal): {str(e)}", exc_info=True)
            # Rollback chat insertion attempt
            try:
                await self.session.rollback()
            except Exception:
                pass

    async def commit_terragrunt_file(
        self,
        terragrunt_content: str,
        tenant: str,
        user_code: str,
        environment: str,
        github_repository: str,
        branch_name: str,
        commit_message: str = None,
        resource_type: str = None,
        service_name: str = None,
        resource_type_ref: str = None,
        existing_monitor_id: str = None,
        product_name: str = None,
        product_code: str = None,
        resource_group_code: str = None,
        region: str = None,
        parameters: Dict[str, Any] = None,
        infra_vendor: str = None,
        service_code: str = None
    ) -> Dict[str, Any]:
        """
        Commit a terragrunt.hcl file to GitHub repository, apply it, and update the repository.

        Business Logic:
        1. Validates GitHub repository format and parameters
        2. Validates GitHub token format
        3. Validates tenant, environment and content
        4. Determines region based on environment from settings (AWS only)
        5. Uses version index from settings (INFRA_VERSION_INDEX)
        6. Uses resource type from parameter or settings (INFRA_RESOURCE_TYPE)
        7. Extracts identifier/service from HCL content
        8. Constructs file path based on provider:
           - AWS: tenant/{tenant}/{environment}/{version_index}/{region}/aws/{resource_type}/{identifier}/terragrunt.hcl
           - Datadog (non-PR): tenant/{tenant}/{environment}/{version_index}/services/{service_name}/{identifier}/terragrunt.hcl
           - Datadog (PR workflow): environment/{product_name}-{env}-{version_index}/{region}/services/{service_name}/terragrunt.hcl
        9. Generates commit message if not provided
        10. Clones repository to temporary directory (gets latest code)
        11. Writes terragrunt file locally
        12. Runs 'terragrunt apply --auto-approve' in the file directory
        13. After successful apply, reads the final file content
        14. Pushes file to GitHub using GitHub API
        15. Returns commit information and apply output

        Args:
            terragrunt_content: Terragrunt HCL file content (must contain 'identifier' or 'service' field)
            tenant: Tenant name
            environment: Environment name (dev, staging, prod, etc.)
            github_repository: Repository in format "owner/repo"
            branch_name: Target branch
            commit_message: Optional custom commit message
            resource_type: Optional resource type (e.g., s3-bucket, sqs, datadog/monitor). Uses INFRA_RESOURCE_TYPE if not provided
            service_name: Optional service name for Datadog monitors (e.g., "payment-api", "user-service"). Required for Datadog monitors with PR workflow.
            resource_type_ref: Optional resource type reference for Datadog monitors (e.g., "sqs", "s3"). Deprecated - use service_name instead.
            existing_monitor_id: Optional existing Datadog monitor ID for import into Terraform state
            product_name: Optional product/application name for Datadog monitors (e.g., "payment-gateway"). Required for Datadog monitors with PR workflow.
            region: Optional region for Datadog monitors (e.g., "ap-south-1", "us-west-2"). Required for Datadog monitors with PR workflow.

        Note:
            GitHub token is read from environment variables (GITHUB_TOKEN)
            Region is automatically determined from INFRA_REGION_{ENV} settings (AWS only)
            Version index is read from INFRA_VERSION_INDEX (default: "01")
            Resource type defaults to INFRA_RESOURCE_TYPE (default: "s3-bucket")
            Terragrunt must be installed and available in PATH

        Returns:
            Dict with:
            - success: Boolean indicating success
            - commit_sha: Git commit SHA
            - file_path: Path where file was committed
            - identifier: Extracted identifier from HCL
            - terragrunt_apply_output: Output from terragrunt apply
            - terraform_outputs: Terraform outputs (e.g., monitor_id)
            - message: Result message

        Raises:
            GitHubValidationError: If validation fails or identifier not found in HCL
            Exception: If git operations or terragrunt apply fails
        """

        print("******************",tenant,"*****************************")
        # Step 1: Validate repository format
        if "/" not in github_repository:
            raise GitHubValidationError([
                f"Invalid GitHub repository format: '{github_repository}'. Expected format: 'owner/repo'"
            ])

        owner, repo = github_repository.split("/", 1)

        # Step 2: Validate repository parameters
        GitHubValidator.validate_repository_params(owner, repo)

        # Step 3: Validate GitHub token format
        GitHubValidator.validate_token_format(self.github_token)

        # Step 4: Validate tenant, environment, content, and branch
        errors = []
        if not tenant or not tenant.strip():
            errors.append("Tenant name cannot be empty")

        if not environment or not environment.strip():
            errors.append("Environment name cannot be empty")

        if not terragrunt_content or not terragrunt_content.strip():
            errors.append("Terragrunt content cannot be empty")

        if not branch_name or not branch_name.strip():
            errors.append("Branch name cannot be empty")

        if errors:
            raise GitHubValidationError(errors)

        # Step 5: Get version index from settings
        version_index = settings.infra_version_index

        # Step 6: Get resource type from parameter or settings
        resource_type_folder = resource_type if resource_type else settings.infra_resource_type

        # Step 7: Determine provider type
        provider = 'datadog' if 'datadog' in resource_type_folder.lower() else 'aws'

        # Step 8: Extract identifier from HCL content (skip for gateway, S3, and SQS - they use parameters instead)
        if resource_type_folder != 'gateway' and resource_type_folder not in ['s3', 's3-bucket', 's3_bucket', 'sqs', 'sqs-queue', 'sqs_queue']:
            identifier = self._extract_identifier_from_hcl(terragrunt_content)
        else:
            # Gateway, S3, and SQS build identifier from parameters later
            identifier = None

        # Step 8b: Fix the source path in HCL to use correct number of ../ (skip for gateway, S3, and SQS)
        if resource_type_folder != 'gateway' and resource_type_folder not in ['s3', 's3-bucket', 's3_bucket', 'sqs', 'sqs-queue', 'sqs_queue']:
            terragrunt_content = self._fix_source_path(terragrunt_content, resource_type_folder)

        # Step 9: Construct file path based on provider (skip for gateway, S3, and SQS - they use PR workflow)
        if resource_type_folder != 'gateway' and resource_type_folder not in ['s3', 's3-bucket', 's3_bucket', 'sqs', 'sqs-queue', 'sqs_queue']:
            if provider == 'datadog':
                # Datadog: tenant/{tenant}/{env}/{version}/services/{service_name}/terragrunt.hcl
                if not service_name:
                    raise GitHubValidationError([
                        "service_name is required for Datadog monitors (e.g., 'payment-api', 'user-service')"
                    ])
                # Sanitize service_name and identifier for file paths (replace consecutive spaces/underscores/hyphens with single hyphen)
                service_name_sanitized = re.sub(r'[\s_-]+', '-', service_name.strip()).strip('-').lower()
                identifier_sanitized = re.sub(r'[\s_-]+', '-', identifier).strip('-').lower()
                file_path = f"tenant/{tenant.strip()}/{environment.strip()}/{version_index}/services/{service_name_sanitized}/{identifier_sanitized}/terragrunt.hcl"
                path_description = f"services/{service_name}/{identifier}"
            else:
                # AWS: tenant/{tenant}/{env}/{version}/{region}/aws/{resource_type}/{identifier}/terragrunt.hcl
                region = self._get_region_for_environment(environment)
                # Sanitize identifier for file paths (replace consecutive spaces/underscores/hyphens with single hyphen)
                identifier_sanitized = re.sub(r'[\s_-]+', '-', identifier).strip('-').lower()
                file_path = f"tenant/{tenant.strip()}/{environment.strip()}/{version_index}/{region}/aws/{resource_type_folder}/{identifier_sanitized}/terragrunt.hcl"
                path_description = f"{resource_type_folder}/{identifier} for {region}"

            # Step 10: Generate commit message if not provided
            if not commit_message:
                commit_message = f"Add {path_description} configuration for {tenant}/{environment}/{version_index}"
        else:
            # Gateway and S3: Skip path construction here - it will be done in PR workflow section
            file_path = None
            path_description = None

        # Step 11: Check workflow type and execute accordingly
        if settings.datadog_use_pr_workflow:
            # PR Workflow: Skip cloning and terragrunt operations, push directly via GitHub API
            logger.info("PR workflow enabled - skipping clone and terragrunt operations")
            print("\n🔀 PR workflow enabled - pushing directly to feature branch\n")

            # Use environment as the base branch for GitOps (dev/staging/prod)
            # Normalize environment for branch name (staging -> stage)
            base_branch = self._normalize_environment_for_path(environment)

            # For Datadog monitors with PR workflow, use list-based file structure
            if provider == 'datadog':
                # Single file per service: environment/{product_name}-{env}-{version_index}/{region}/services/{service_name}/terragrunt.hcl
                if not service_name:
                    raise GitHubValidationError([
                        "service_name is required for Datadog monitors (e.g., 'payment-api', 'user-service')"
                    ])
                if not product_name:
                    raise GitHubValidationError([
                        "product_name is required for Datadog monitors (e.g., application name)"
                    ])
                if not region:
                    raise GitHubValidationError([
                        "region is required for Datadog monitors (e.g., 'ap-south-1', 'us-west-2')"
                    ])
                # Sanitize names for file paths (replace consecutive spaces/underscores/hyphens with single hyphen)
                product_name_sanitized = re.sub(r'[\s_-]+', '-', product_name.strip()).strip('-').lower()
                service_name_sanitized = re.sub(r'[\s_-]+', '-', service_name.strip()).strip('-').lower()
                env_sanitized = self._normalize_environment_for_path(environment)  # staging -> stage
                region_sanitized = self._normalize_region_for_path(region)  # aws-ap-south-1 -> ap-south-1

                # Construct path: environment/{product_name}-{env}-{version_index}/{region}/services/{service_name}/terragrunt.hcl
                file_path = f"environment/{product_name_sanitized}-{env_sanitized}-{version_index}/{region_sanitized}/services/{service_name_sanitized}/terragrunt.hcl"
                path_description = f"services/{service_name_sanitized}"

                logger.info(f"Using list-based file structure: {file_path}")
                print(f"\n📄 List-based file: {file_path}\n")

                # Check if file exists on base branch
                logger.info(f"Checking if file exists on {base_branch}")
                print(f"\n🔍 Checking if file exists on {base_branch}...\n")

                existing_file = GitHubIntegration.get_file_content(
                    token=self.github_token,
                    base_url=self.github_base_url,
                    owner=owner,
                    repo=repo,
                    file_path=file_path,
                    branch=base_branch
                )

                # Generate monitor item from template
                monitor_item_template_path = os.path.join(
                    os.path.dirname(__file__),
                    "../../templates/terragrunt/datadog/monitor/monitor_item.hcl"
                )
                with open(monitor_item_template_path, "r") as f:
                    monitor_item_template = f.read()

                # Build monitor item from the original terragrunt_content template vars
                # Extract the template variables from the original content
                monitor_item = monitor_item_template
                for key, value in {
                    "identifier": identifier,
                    "monitor_name": self._extract_value_from_hcl(terragrunt_content, "name"),
                    "monitor_type": self._extract_value_from_hcl(terragrunt_content, "type"),
                    "monitor_query": self._extract_value_from_hcl(terragrunt_content, "query"),
                    "monitor_message": self._extract_value_from_hcl(terragrunt_content, "message"),
                    "threshold_critical": self._extract_value_from_hcl(terragrunt_content, "critical", nested=True),
                    "evaluation_delay": self._extract_value_from_hcl(terragrunt_content, "evaluation_delay"),
                    "notify_audit": self._extract_value_from_hcl(terragrunt_content, "notify_audit"),
                    "include_tags": self._extract_value_from_hcl(terragrunt_content, "include_tags"),
                    "resource_kind": self._extract_tag_value(terragrunt_content, "resource_kind"),
                    "severity": self._extract_tag_value(terragrunt_content, "severity"),
                    "source": settings.app_name.lower(),
                    "tenant": tenant,
                    "environment": environment
                }.items():
                    monitor_item = monitor_item.replace(f"${{{key}}}", str(value))

                if existing_file["exists"]:
                    # File exists, check if monitor with same identifier exists (UPDATE) or append (CREATE)
                    logger.info("File exists, checking for existing monitor with same identifier")
                    print(f"\n✅ File exists - checking for identifier: {identifier}\n")

                    existing_content = existing_file["content"]

                    # Step 1: Ensure create_alarms = true
                    existing_content = self._ensure_create_alarms(existing_content)

                    # Step 2: Parse existing monitors list
                    # Extract the content inside monitors = [...] properly
                    existing_monitors_str = self._extract_monitors_list_content(existing_content)

                    if existing_monitors_str:
                        # Monitors section exists - update it
                        logger.info("Monitors section found, updating it")

                        # Check if a monitor with the same identifier exists
                        monitor_found = False
                        updated_monitors_list = []

                        # Extract monitor blocks properly (respects quoted strings)
                        existing_blocks = self._extract_monitor_blocks(existing_monitors_str)
                        logger.info(f"Found {len(existing_blocks)} existing monitor(s) in file")

                        def normalize_monitor_indentation(block: str) -> str:
                            """
                            Normalize indentation of a monitor block to match monitor_item.hcl template.
                            Note: Base indentation is NOT included here as the template placeholder
                            position already provides it.
                            """
                            lines = block.strip().split('\n')

                            # Find the last non-empty line to identify the final closing brace
                            last_non_empty_idx = len(lines) - 1
                            while last_non_empty_idx >= 0 and not lines[last_non_empty_idx].strip():
                                last_non_empty_idx -= 1

                            normalized = []
                            for i, line in enumerate(lines):
                                stripped = line.lstrip()
                                if not stripped:
                                    continue
                                # Apply relative indentation matching monitor_item.hcl structure
                                # (base 4 spaces from template position not included here)
                                if stripped.startswith('{'):
                                    # Opening brace of monitor (0 relative spaces)
                                    normalized.append('{')
                                elif i == last_non_empty_idx and stripped == '}':
                                    # Final closing brace of monitor (4 relative spaces)
                                    normalized.append('    }')
                                elif stripped.startswith('}') or stripped.startswith(']'):
                                    # Nested closing braces/brackets (6 relative spaces)
                                    normalized.append('      ' + stripped)
                                elif stripped.startswith('tags = [') or stripped.startswith('monitor_thresholds = {'):
                                    # Start of nested structures (6 relative spaces)
                                    normalized.append('      ' + stripped)
                                elif stripped.startswith('"') or stripped.startswith('critical'):
                                    # Array items or nested properties (8 relative spaces)
                                    normalized.append('        ' + stripped)
                                else:
                                    # Regular properties at root level (6 relative spaces)
                                    normalized.append('      ' + stripped)
                            return '\n'.join(normalized)

                        for monitor_block in existing_blocks:
                            # Extract identifier from this block
                            identifier_match = re.search(r'identifier\s*=\s*"([^"]+)"', monitor_block)

                            if identifier_match and identifier_match.group(1) == identifier:
                                # Found existing monitor with same identifier - replace it
                                logger.info(f"Found existing monitor with identifier {identifier} - replacing")
                                print(f"\n🔄 Replacing existing monitor: {identifier}\n")
                                updated_monitors_list.append(normalize_monitor_indentation(monitor_item))
                                monitor_found = True
                            else:
                                # Keep existing monitor with normalized indentation
                                updated_monitors_list.append(normalize_monitor_indentation(monitor_block))

                        if not monitor_found:
                            # Monitor not found, append new one
                            logger.info(f"Monitor with identifier {identifier} not found - appending")
                            print(f"\n➕ Appending new monitor: {identifier}\n")
                            updated_monitors_list.append(normalize_monitor_indentation(monitor_item))

                        # Join all monitors with comma, newline, and consistent base indentation (4 spaces)
                        monitors_list = ",\n    ".join(updated_monitors_list)

                        # Replace monitors list in existing content
                        # Find monitors = [ ... ] and replace the content
                        monitors_start = existing_content.find('monitors')
                        bracket_start = existing_content.find('[', monitors_start)
                        bracket_end = bracket_start
                        bracket_depth = 0
                        in_string = False
                        escape_next = False
                        i = bracket_start

                        while i < len(existing_content):
                            char = existing_content[i]

                            if escape_next:
                                escape_next = False
                                i += 1
                                continue

                            if char == '\\':
                                escape_next = True
                                i += 1
                                continue

                            if char == '"' and not in_string:
                                in_string = True
                                i += 1
                                continue

                            if char == '"' and in_string:
                                in_string = False
                                i += 1
                                continue

                            if not in_string:
                                if char == '[':
                                    bracket_depth += 1
                                elif char == ']':
                                    bracket_depth -= 1
                                    if bracket_depth == 0:
                                        bracket_end = i
                                        break

                            i += 1

                        # Build new monitors section with proper indentation
                        # Add 4 spaces before first monitor to match template structure
                        new_monitors_section = f"[\n    {monitors_list}\n  ]"
                        final_content = existing_content[:bracket_start] + new_monitors_section + existing_content[bracket_end + 1:]
                    else:
                        # Monitors section doesn't exist - ADD it to existing file
                        logger.info("No monitors section found, adding it to existing file")
                        print("\n➕ No monitors section found - adding it to existing file\n")

                        # Find inputs block closing brace and add monitors section before it
                        inputs_pattern = r'(inputs\s*=\s*\{)(.*?)(\n\})'
                        match = re.search(inputs_pattern, existing_content, re.DOTALL)

                        if match:
                            inputs_start = match.group(1)
                            inputs_content = match.group(2)
                            inputs_end = match.group(3)

                            # Add monitors section before closing brace
                            # Strip leading spaces from monitor_item and add proper indentation
                            new_monitors_section = f"\n\n  monitors = [\n    {monitor_item.strip()}\n  ]"
                            final_content = existing_content.replace(
                                match.group(0),
                                f"{inputs_start}{inputs_content}{new_monitors_section}{inputs_end}"
                            )
                        else:
                            # Fallback: couldn't find inputs block, log warning and use template
                            logger.warning("Could not find inputs block in existing file, using full template as fallback")
                            print("\n⚠️  Could not find inputs block - using full template\n")
                            list_template_path = os.path.join(
                                os.path.dirname(__file__),
                                "../../templates/terragrunt/datadog/monitor/terragrunt_list.hcl"
                            )
                            with open(list_template_path, "r") as f:
                                list_template = f.read()
                            # Strip leading/trailing whitespace from monitor_item to match template placeholder position
                            final_content = list_template.replace("${monitors_list}", monitor_item.strip())
                else:
                    # File doesn't exist, create new with single monitor
                    logger.info("File doesn't exist, creating new with single monitor")
                    print("\n📝 File doesn't exist - creating new file\n")

                    list_template_path = os.path.join(
                        os.path.dirname(__file__),
                        "../../templates/terragrunt/datadog/monitor/terragrunt_list.hcl"
                    )
                    with open(list_template_path, "r") as f:
                        list_template = f.read()

                    # Strip leading/trailing whitespace from monitor_item to match template placeholder position
                    final_content = list_template.replace("${monitors_list}", monitor_item.strip())

                terragrunt_content = final_content
                commit_message = f"{'Update' if existing_file['exists'] else 'Add'} monitor {identifier}"

            elif resource_type_folder == 'gateway':
                # Gateway: environment/{product}-{env}-{version}/{region}/gateway/terragrunt.hcl

                # Validate required parameters
                if not product_name:
                    raise GitHubValidationError([
                        "product_name is required for gateway routes"
                    ])
                if not region:
                    raise GitHubValidationError([
                        "region is required for gateway routes"
                    ])
                if not parameters:
                    raise GitHubValidationError([
                        "parameters is required for gateway routes"
                    ])

                # Extract and validate gateway-specific parameters
                api_name = parameters.get('api_name')
                method = parameters.get('method')
                route = parameters.get('route')

                if not api_name:
                    raise GitHubValidationError([
                        "parameters.api_name is required for gateway routes"
                    ])
                if not method:
                    raise GitHubValidationError([
                        "parameters.method is required for gateway routes"
                    ])
                if not route:
                    raise GitHubValidationError([
                        "parameters.route is required for gateway routes"
                    ])

                # FORMAT VALIDATION: Validate HTTP method, route path, and API name format
                try:
                    KongRouteValidator.validate_create_route_request(
                        api_name=api_name,
                        http_method=method,
                        route_path=route,
                        product_name=product_name,
                        region=region
                    )
                except KongRouteValidationError as e:
                    raise GitHubValidationError(e.errors)

                # STEP 1: SAVE ROUTE TO DB FIRST (Database-First Pattern)
                # This prevents orphan routes if PR creation fails
                logger.info("=" * 80)
                logger.info("🗄️  GATEWAY DATABASE-FIRST PATTERN: SAVING ROUTE TO DB")
                logger.info(f"   API: {api_name}")
                logger.info(f"   Method: {method}")
                logger.info(f"   Route: {route}")
                logger.info("=" * 80)

                if not self.session or not self.kong_route_repository:
                    raise GitHubValidationError([
                        "Database session is required for gateway route tracking. "
                        "Please contact your administrator."
                    ])

                # DUPLICATE CHECK: Check if route already exists (if enabled via feature flag)
                if settings.kong_enable_duplicate_check:
                    logger.info("Duplicate check enabled - verifying route uniqueness")

                    existing_route = await self.kong_route_repository.check_route_exists(
                        api_name=api_name,
                        http_method=method.upper(),
                        route_path=route,
                        services_code=parameters.get('services_mst_code')  # Optional
                    )

                    if existing_route:
                        logger.warning(f"Route already exists: {existing_route.id}")

                        # Enhanced error message (if feature flag enabled)
                        if settings.kong_enable_enhanced_error_messages:
                            error_msg = await self._build_enhanced_duplicate_error(
                                existing_route=existing_route,
                                method=method,
                                route=route,
                                api_name=api_name
                            )
                        else:
                            # Simple error message
                            error_msg = (
                                f"Route already exists: {method.upper()} {route} for API '{api_name}'. "
                                f"Route code: {existing_route.code}. "
                                f"Note: Same route path with different HTTP methods or different APIs is allowed."
                            )

                        raise GitHubValidationError([error_msg])
                else:
                    # Duplicate check disabled - log warning
                    logger.warning(
                        "⚠️  DUPLICATE CHECK DISABLED - Proceeding without uniqueness validation. "
                        f"Route: {api_name} {method} {route}"
                    )
                    print("\n⚠️  WARNING: Duplicate check is DISABLED via feature flag\n")

                # Create route config record
                route_data = make_kong_route_config(
                    api_name=api_name,
                    http_method=method,
                    route_path=route,
                    services_mst_code=parameters.get('services_mst_code'),  # Optional, nullable
                    creation_status=DeploymentStatusEnum.INITIATED,
                    creation_status_updated_by=None  # Could be extracted from JWT in future
                )

                saved_route = await self.kong_route_repository.create(**route_data)
                await self.session.commit()  # COMMIT 1: Route persisted

                logger.info(f"✅ Route saved to DB: ID={saved_route.id}, Code={saved_route.code}")
                print(f"\n✅ Route saved to database: {saved_route.code}\n")

                # TRY BLOCK: Gateway file operations (if this fails, route status updated to FAILED)
                try:
                    # Sanitize names for file paths
                    product_name_sanitized = re.sub(r'[\s_-]+', '-', product_name.strip()).strip('-').lower()
                    env_sanitized = self._normalize_environment_for_path(environment)
                    region_sanitized = self._normalize_region_for_path(region)

                    # Construct gateway custom path
                    file_path = f"environment/{product_name_sanitized}-{env_sanitized}-{version_index}/{region_sanitized}/gateway/terragrunt.hcl"
                    path_description = f"gateway routes"

                    logger.info(f"Using gateway file structure: {file_path}")
                    print(f"\n📄 Gateway file: {file_path}\n")

                    # Check if file exists on base branch
                    logger.info(f"Checking if file exists on {base_branch}")
                    print(f"\n🔍 Checking if file exists on {base_branch}...\n")

                    existing_file = GitHubIntegration.get_file_content(
                        token=self.github_token,
                        base_url=self.github_base_url,
                        owner=owner,
                        repo=repo,
                        file_path=file_path,
                        branch=base_branch
                    )

                    # If file doesn't exist, raise error
                    if not existing_file["exists"]:
                        raise GitHubValidationError([
                            f"Gateway configuration file does not exist at {file_path}. "
                            "Please contact your administrator to set up the initial gateway configuration."
                        ])

                    logger.info("Gateway configuration file found - ready for route update")
                    print("\n✅ Gateway configuration file found\n")

                    # Build identifier for gateway
                    identifier = f"{api_name}-{method}".lower().replace(' ', '-')

                    # Get existing content
                    existing_content = existing_file["content"]

                    # Check if API exists in kong_configs
                    api_pattern = f'"{api_name}"'
                    if api_pattern not in existing_content:
                        raise GitHubValidationError([
                            f"API service '{api_name}' does not exist in current configuration. "
                            "Please contact your administrator."
                        ])

                    logger.info(f"API '{api_name}' found in configuration")
                    print(f"\n✅ API '{api_name}' found in configuration\n")

                    # HCL Content Duplicate Validation (ALWAYS enforced)
                    logger.info(f"Checking if route already exists in gateway configuration file...")
                    route_exists_in_file = self._check_route_exists_in_hcl_content(
                        existing_content,
                        api_name,
                        method,
                        route
                    )

                    if route_exists_in_file:
                        error_msg = (
                            f"Route '{route}' already exists in {method} method for API '{api_name}' "
                            f"in gateway configuration. Duplicate routes within the same API and method are not allowed."
                        )
                        logger.error(f"❌ HCL duplicate detected: {error_msg}")
                        raise GitHubValidationError([error_msg])

                    logger.info("✅ No duplicate found in gateway configuration file")
                    print(f"\n✅ Route validation passed - no duplicate in configuration file\n")

                    # Add route to the bottom of the method array
                    final_content = self._add_route_to_method_array(
                        existing_content,
                        api_name,
                        method,
                        route
                    )

                    terragrunt_content = final_content
                    commit_message = f"Add {method} route to {api_name}: {route}"

                except Exception as gateway_error:
                    # Gateway file operations failed - update route status to FAILED
                    from datetime import datetime

                    error_msg = str(gateway_error)[:500]
                    logger.error(f"=" * 80)
                    logger.error(f"❌ GATEWAY FILE OPERATIONS FAILED")
                    logger.error(f"   Route ID: {saved_route.id}")
                    logger.error(f"   Route Code: {saved_route.code}")
                    logger.error(f"   Error: {error_msg}")
                    logger.error(f"=" * 80)

                    # Update route status to FAILED (following alert_config pattern)
                    saved_route.creation_status = DeploymentStatusEnum.FAILED
                    saved_route.creation_status_updated_at = datetime.utcnow()

                    await self.session.commit()  # COMMIT: Failure state persisted

                    logger.info(f"✅ Route status updated to FAILED in database")
                    print(f"\n❌ Route saved with FAILED status: {saved_route.code}\n")
                    print(f"   Error: {error_msg}\n")

                    # Re-raise the original exception so endpoint returns proper error
                    raise

            elif resource_type_folder in ['s3', 's3-bucket', 's3_bucket']:
                # S3 Bucket: environment/{product}-{env}-{version}/{region}/buckets/{identifier}/terragrunt.hcl

                # Validate required parameters
                if not product_name:
                    raise GitHubValidationError([
                        "product_name is required for S3 buckets"
                    ])

                # If region not provided, use environment-based configuration
                if not region:
                    region = self._get_region_for_environment(environment)
                    logger.info(f"Region not provided for S3 bucket, using environment default: {region}")
                    print(f"\nℹ️  Region not provided - using {environment} default: {region}\n")

                if not parameters:
                    raise GitHubValidationError([
                        "parameters is required for S3 buckets"
                    ])

                # Extract identifier from parameters
                identifier = parameters.get('identifier')
                if not identifier:
                    raise GitHubValidationError([
                        "parameters.identifier is required for S3 buckets"
                    ])

                # ====================================================================================
                # STEP 1: DATABASE-FIRST PATTERN - Save S3 bucket record to infrastructure_mst
                # ====================================================================================
                if not self.session or not self.infrastructure_repository:
                    raise GitHubValidationError([
                        "Database session required for S3 bucket GitOps tracking. "
                        "Please ensure the service is initialized with a database session."
                    ])

                # Use tenant code from JWT (passed as tenant parameter from endpoint)
                tenant_code = tenant
                if not tenant_code:
                    raise GitHubValidationError([
                        "Tenant code is required for S3 buckets"
                    ])

                # Use product_code as application code (passed from endpoint)
                application_code = product_code
                if not application_code:
                    raise GitHubValidationError([
                        "product_code (application_code) is required for S3 buckets"
                    ])

                # Use resource_group_code from request (optional - can be None)
                # Frontend can optionally provide resource_group_code
                # If not provided, infrastructure_mst will have resource_group_mst_code = NULL
                rg_code = resource_group_code  # From method parameter (passed from endpoint)

                # Convert environment string to enum (EnvironmentEnum uses lowercase values)
                try:
                    env_enum = EnvironmentEnum(environment.lower())
                except ValueError:
                    raise GitHubValidationError([
                        f"Invalid environment: {environment}. Must be one of: dev, staging, prod"
                    ])

                # Check if S3 bucket already exists in database
                logger.info(f"🔍 Checking if S3 bucket '{identifier}' already exists in database for {tenant_code}/{environment}")
                existing_bucket = await self.infrastructure_repository.check_s3_bucket_exists(
                    bucket_identifier=identifier,
                    tenant_code=tenant_code,
                    environment=env_enum
                )

                if existing_bucket:
                    raise GitHubValidationError([
                        f"S3 bucket '{identifier}' already tracked in database for tenant '{tenant_code}' in '{environment}' environment. "
                        f"Bucket code: {existing_bucket.code}"
                    ])

                logger.info(f"✅ Bucket '{identifier}' not found in database - proceeding with creation")

                # Get infrastructure type ref code for S3
                logger.info(f"🔍 Looking up infrastructure type for AWS S3")
                infra_type_code = await self._get_infrastructuretype_ref_code(
                    vendor=InfraVendorEnum.aws,
                    resource_type="s3"
                )
                logger.info(f"✅ Found infrastructure type: {infra_type_code}")

                # Construct infra_vendor_accounts_mst_code
                vendor = "aws"
                infra_vendor_accounts_code = f"{vendor}_{tenant_code}_{environment}".lower()
                logger.info(f"📝 Using vendor account code: {infra_vendor_accounts_code}")

                # Create infrastructure record using factory
                bucket_data = make_infrastructure_mst_s3(
                    identifier=identifier,
                    tenant_code=tenant_code,
                    application_code=application_code,
                    environment=env_enum,
                    region=region if region else self._get_region_for_environment(environment),
                    infrastructuretype_ref_code=infra_type_code,
                    infra_vendor_accounts_mst_code=infra_vendor_accounts_code,
                    resource_group_mst_code=rg_code,  # Can be None
                    infra_status=DeploymentStatusEnum.INITIATED,
                    infra_status_updated_by=None  # Could extract from JWT
                )
                
                logger.info(f"💾 Saving S3 bucket record to infrastructure_mst")
                print(f"\n💾 Saving S3 bucket record to database...\n")
                saved_bucket = await self.infrastructure_repository.create(**bucket_data)
                await self.session.commit()  # COMMIT 1: Bucket record persisted FIRST

                logger.info(f"=" * 80)
                logger.info(f"✅ S3 BUCKET SAVED TO DATABASE (COMMIT 1)")
                logger.info(f"   Bucket ID: {saved_bucket.id}")
                logger.info(f"   Bucket Code: {saved_bucket.code}")
                logger.info(f"   Status: {saved_bucket.infra_status.value}")
                logger.info(f"=" * 80)
                print(f"\n✅ Bucket saved to database:\n")
                print(f"   - Code: {saved_bucket.code}")
                print(f"   - ID: {saved_bucket.id}")
                print(f"   - Status: {saved_bucket.infra_status.value}\n")

                # ====================================================================================
                # STEP 2: TRY BLOCK - GitHub file operations (if fails, update status to FAILED)
                # ====================================================================================
                try:
                    # Sanitize names for file paths
                    product_name_sanitized = re.sub(r'[\s_-]+', '-', product_name.strip()).strip('-').lower()
                    env_sanitized = self._normalize_environment_for_path(environment)  # staging -> stage
                    region_sanitized = self._normalize_region_for_path(region)  # aws-ap-south-1 -> ap-south-1
                    identifier_sanitized = re.sub(r'[\s_-]+', '-', identifier.strip()).strip('-').lower()

                    # Construct file path
                    file_path = f"environment/{product_name_sanitized}-{env_sanitized}-{version_index}/{region_sanitized}/buckets/{identifier_sanitized}/terragrunt.hcl"
                    path_description = f"S3 bucket {identifier}"

                    logger.info(f"Using S3 bucket file structure: {file_path}")
                    print(f"\n📄 S3 bucket file: {file_path}\n")

                    # Check if file exists on base branch
                    logger.info(f"Checking if bucket file exists on {base_branch}")
                    print(f"\n🔍 Checking if bucket already exists on {base_branch}...\n")

                    existing_file = GitHubIntegration.get_file_content(
                        token=self.github_token,
                        base_url=self.github_base_url,
                        owner=owner,
                        repo=repo,
                        file_path=file_path,
                        branch=base_branch
                    )

                    # VALIDATION: File must NOT exist (CREATE only)
                    if existing_file["exists"]:
                        raise GitHubValidationError([
                            f"S3 bucket '{identifier}' already exists at {file_path}. "
                            "Cannot create duplicate bucket. Please use a different identifier."
                        ])

                    logger.info("Bucket does not exist - proceeding with creation")
                    print(f"\n✅ Bucket does not exist - proceeding with creation\n")

                    # Use terragrunt_content from request AS-IS
                    # NO modification needed - identifier is auto-extracted by Terragrunt
                    terragrunt_content = terragrunt_content
                    commit_message = f"Add S3 bucket {identifier} configuration"

                except Exception as s3_error:
                    # S3 file operations failed - update bucket status to FAILED
                    from datetime import datetime

                    error_msg = str(s3_error)[:500]
                    logger.error(f"=" * 80)
                    logger.error(f"❌ S3 BUCKET FILE OPERATIONS FAILED")
                    logger.error(f"   Bucket ID: {saved_bucket.id}")
                    logger.error(f"   Bucket Code: {saved_bucket.code}")
                    logger.error(f"   Error: {error_msg}")
                    logger.error(f"=" * 80)

                    # Update bucket status to FAILED (following alert_config/kong pattern)
                    saved_bucket.infra_status = DeploymentStatusEnum.FAILED
                    saved_bucket.infra_status_updated_at = datetime.utcnow()

                    await self.session.commit()  # COMMIT: Failure state persisted

                    logger.info(f"✅ Bucket status updated to FAILED in database")
                    print(f"\n❌ Bucket saved with FAILED status: {saved_bucket.code}\n")
                    print(f"   Error: {error_msg}\n")

                    # Re-raise the original exception so endpoint returns proper error
                    raise

                except Exception as gateway_error:
                    # Gateway file operations failed - update route status to FAILED
                    from datetime import datetime

                    error_msg = str(gateway_error)[:500]
                    logger.error(f"=" * 80)
                    logger.error(f"❌ GATEWAY FILE OPERATIONS FAILED")
                    logger.error(f"   Route ID: {saved_route.id}")
                    logger.error(f"   Route Code: {saved_route.code}")
                    logger.error(f"   Error: {error_msg}")
                    logger.error(f"=" * 80)

                    # Update route status to FAILED (following alert_config pattern)
                    saved_route.creation_status = DeploymentStatusEnum.FAILED
                    saved_route.creation_status_updated_at = datetime.utcnow()
                    saved_route.creation_error = error_msg  # Store error message (max 500 chars)

                    await self.session.commit()  # COMMIT: Failure state persisted

                    logger.info(f"✅ Route status updated to FAILED in database")
                    print(f"\n❌ Route saved with FAILED status: {saved_route.code}\n")
                    print(f"   Error: {error_msg}\n")

                    # Re-raise the original exception so endpoint returns proper error
                    raise

            elif resource_type_folder in ['sqs', 'sqs-queue', 'sqs_queue']:
                # SQS Queue: environment/{product}-{env}-{version}/{region}/queues/{identifier}/terragrunt.hcl

                # Validate required parameters
                if not product_name:
                    raise GitHubValidationError([
                        "product_name is required for SQS queues"
                    ])

                # If region not provided, use environment-based configuration
                if not region:
                    region = self._get_region_for_environment(environment)
                    logger.info(f"Region not provided for SQS queue, using environment default: {region}")
                    print(f"\nℹ️  Region not provided - using {environment} default: {region}\n")

                if not parameters:
                    raise GitHubValidationError([
                        "parameters is required for SQS queues"
                    ])

                # Extract required parameters
                identifier = parameters.get('identifier')
                if not identifier:
                    raise GitHubValidationError([
                        "parameters.identifier is required for SQS queues"
                    ])

                create_dlq = parameters.get('create_dlq', False)
                fifo_queue = parameters.get('fifo_queue', False)

                # ====================================================================================
                # STEP 1: DATABASE-FIRST PATTERN - Save SQS queue record to infrastructure_mst
                # ====================================================================================
                if not self.session or not self.infrastructure_repository:
                    raise GitHubValidationError([
                        "Database session required for SQS queue GitOps tracking. "
                        "Please ensure the service is initialized with a database session."
                    ])

                # Use tenant code from JWT (passed as tenant parameter from endpoint)
                tenant_code = tenant
                if not tenant_code:
                    raise GitHubValidationError([
                        "Tenant code is required for SQS queues"
                    ])

                # Use product_code as application code (passed from endpoint)
                application_code = product_code
                if not application_code:
                    raise GitHubValidationError([
                        "product_code (application_code) is required for SQS queues"
                    ])

                # Use resource_group_code from request (optional - can be None)
                rg_code = resource_group_code

                # Convert environment string to enum
                try:
                    env_enum = EnvironmentEnum(environment.lower())
                except ValueError:
                    raise GitHubValidationError([
                        f"Invalid environment: {environment}. Must be one of: dev, staging, prod"
                    ])

                # Check if SQS queue already exists in database
                logger.info(f"🔍 Checking if SQS queue '{identifier}' already exists in database for {tenant_code}/{environment}")
                existing_queue = await self.infrastructure_repository.check_sqs_queue_exists(
                    queue_identifier=identifier,
                    tenant_code=tenant_code,
                    environment=env_enum
                )

                if existing_queue:
                    raise GitHubValidationError([
                        f"SQS queue '{identifier}' already tracked in database for tenant '{tenant_code}' in '{environment}' environment. "
                        f"Queue code: {existing_queue.code}"
                    ])

                logger.info(f"✅ Queue '{identifier}' not found in database - proceeding with creation")

                # Get infrastructure type ref code for SQS
                logger.info(f"🔍 Looking up infrastructure type for AWS SQS")
                infra_type_code = await self._get_infrastructuretype_ref_code(
                    vendor=InfraVendorEnum.aws,
                    resource_type="sqs"
                )
                logger.info(f"✅ Found infrastructure type: {infra_type_code}")

                # Construct infra_vendor_accounts_mst_code
                vendor = "aws"
                infra_vendor_accounts_code = f"{vendor}_{tenant_code}_{environment}".lower()
                logger.info(f"📝 Using vendor account code: {infra_vendor_accounts_code}")

                # Create infrastructure record using factory
                queue_data = make_infrastructure_mst_sqs(
                    identifier=identifier,
                    tenant_code=tenant_code,
                    application_code=application_code,
                    environment=env_enum,
                    region=region if region else self._get_region_for_environment(environment),
                    infrastructuretype_ref_code=infra_type_code,
                    infra_vendor_accounts_mst_code=infra_vendor_accounts_code,
                    resource_group_mst_code=rg_code,
                    infra_status=DeploymentStatusEnum.INITIATED,
                    infra_status_updated_by=None
                )

                logger.info(f"💾 Saving SQS queue record to infrastructure_mst")
                print(f"\n💾 Saving SQS queue record to database...\n")
                saved_queue = await self.infrastructure_repository.create(**queue_data)
                await self.session.commit()  # COMMIT 1: Queue record persisted FIRST

                logger.info(f"=" * 80)
                logger.info(f"✅ SQS QUEUE SAVED TO DATABASE (COMMIT 1)")
                logger.info(f"   Queue ID: {saved_queue.id}")
                logger.info(f"   Queue Code: {saved_queue.code}")
                logger.info(f"   Status: {saved_queue.infra_status.value}")
                logger.info(f"=" * 80)
                print(f"\n✅ Queue saved to database:\n")
                print(f"   - Code: {saved_queue.code}")
                print(f"   - ID: {saved_queue.id}")
                print(f"   - Status: {saved_queue.infra_status.value}\n")

                # ====================================================================================
                # STEP 2: TRY BLOCK - GitHub file operations (if fails, update status to FAILED)
                # ====================================================================================
                try:
                    # Load SQS template and replace parameters
                    template_path = os.path.join(
                        os.path.dirname(__file__),
                        "../../templates/terragrunt/sqs/terragrunt.hcl"
                    )

                    logger.info(f"📄 Loading SQS template from: {template_path}")
                    with open(template_path, "r") as f:
                        template_content = f.read()

                    # Replace create_dlq and fifo_queue parameters
                    terragrunt_content = re.sub(
                        r'create_dlq\s*=\s*(true|false)',
                        f'create_dlq           = {str(create_dlq).lower()}',
                        template_content
                    )
                    terragrunt_content = re.sub(
                        r'fifo_queue\s*=\s*(true|false)',
                        f'fifo_queue           = {str(fifo_queue).lower()}',
                        terragrunt_content
                    )

                    logger.info(f"✅ Template loaded and parameters replaced (create_dlq={create_dlq}, fifo_queue={fifo_queue})")

                    # Sanitize names for file paths
                    product_name_sanitized = re.sub(r'[\s_-]+', '-', product_name.strip()).strip('-').lower()
                    env_sanitized = self._normalize_environment_for_path(environment)
                    region_sanitized = self._normalize_region_for_path(region)
                    identifier_sanitized = re.sub(r'[\s_-]+', '-', identifier.strip()).strip('-').lower()

                    # Construct file path
                    file_path = f"environment/{product_name_sanitized}-{env_sanitized}-{version_index}/{region_sanitized}/queues/{identifier_sanitized}/terragrunt.hcl"
                    path_description = f"SQS queue {identifier}"

                    logger.info(f"Using SQS queue file structure: {file_path}")
                    print(f"\n📄 SQS queue file: {file_path}\n")

                    # Check if file exists on base branch
                    logger.info(f"Checking if queue file exists on {base_branch}")
                    print(f"\n🔍 Checking if queue already exists on {base_branch}...\n")

                    existing_file = GitHubIntegration.get_file_content(
                        token=self.github_token,
                        base_url=self.github_base_url,
                        owner=owner,
                        repo=repo,
                        file_path=file_path,
                        branch=base_branch
                    )

                    # VALIDATION: File must NOT exist (CREATE only)
                    if existing_file["exists"]:
                        raise GitHubValidationError([
                            f"SQS queue '{identifier}' already exists at {file_path}. "
                            "Cannot create duplicate queue. Please use a different identifier."
                        ])

                    logger.info("Queue does not exist - proceeding with creation")
                    print(f"\n✅ Queue does not exist - proceeding with creation\n")

                    commit_message = f"Add SQS queue {identifier} configuration"

                except Exception as sqs_error:
                    # SQS file operations failed - update queue status to FAILED
                    from datetime import datetime

                    error_msg = str(sqs_error)[:500]
                    logger.error(f"=" * 80)
                    logger.error(f"❌ SQS QUEUE FILE OPERATIONS FAILED")
                    logger.error(f"   Queue ID: {saved_queue.id}")
                    logger.error(f"   Queue Code: {saved_queue.code}")
                    logger.error(f"   Error: {error_msg}")
                    logger.error(f"=" * 80)

                    # Update queue status to FAILED
                    saved_queue.infra_status = DeploymentStatusEnum.FAILED
                    saved_queue.infra_status_updated_at = datetime.utcnow()

                    await self.session.commit()  # COMMIT: Failure state persisted

                    logger.info(f"✅ Queue status updated to FAILED in database")
                    print(f"\n❌ Queue saved with FAILED status: {saved_queue.code}\n")
                    print(f"   Error: {error_msg}\n")

                    # Re-raise the original exception so endpoint returns proper error
                    raise

            # Shared PR creation code for ALL resource types (gateway, datadog, etc.)
            import time
            # Sanitize identifier for branch name (replace consecutive spaces/underscores/hyphens with single hyphen)
            branch_identifier = re.sub(r'[\s_-]+', '-', identifier).strip('-').lower()

            # Different branch prefix based on resource type
            if resource_type_folder == 'gateway':
                feature_branch = f"gateway/route-{branch_identifier}-{int(time.time())}"
            elif resource_type_folder in ['s3', 's3-bucket', 's3_bucket']:
                feature_branch = f"s3/bucket-{branch_identifier}-{int(time.time())}"
            elif resource_type_folder in ['sqs', 'sqs-queue', 'sqs_queue']:
                feature_branch = f"sqs/queue-{branch_identifier}-{int(time.time())}"
            else:
                # Default to datadog
                feature_branch = f"datadog/monitor-{branch_identifier}-{int(time.time())}"

            logger.info(f"Creating feature branch {feature_branch} from {base_branch}")
            print(f"\n🌿 Creating feature branch: {feature_branch} from {base_branch}\n")

            # Create the feature branch from the base branch
            GitHubIntegration.create_branch(
                token=self.github_token,
                base_url=self.github_base_url,
                owner=owner,
                repo=repo,
                branch_name=feature_branch,
                from_branch=base_branch
            )

            # Push terragrunt content to the newly created feature branch
            result = GitHubIntegration.update_or_create_file(
                token=self.github_token,
                base_url=self.github_base_url,
                owner=owner,
                repo=repo,
                branch=feature_branch,
                file_path=file_path,
                content=terragrunt_content,
                message=commit_message
            )

            logger.info(f"Successfully pushed to feature branch: {result['file_path']}")

            # Create PR from feature branch to environment branch
            # Different PR title and body based on resource type
            if resource_type_folder == 'gateway':
                pr_title = f"[Kong Gateway] {api_name} - {method} {route}"
                pr_body = f"""## Kong Gateway Route Configuration

**API:** `{api_name}`
**Method:** `{method}`
**Route:** `{route}`
**Environment:** {environment}
**Tenant:** {tenant}

### Changes
- Added {method} route to {api_name} gateway configuration

### Notes
This PR was automatically generated by {settings.app_name}. The GitOps pipeline will handle the Terragrunt apply after PR merge to `{base_branch}`.

---
*Generated by {settings.app_name}*"""
            elif resource_type_folder in ['s3', 's3-bucket', 's3_bucket']:
                # S3 Bucket PR
                pr_title = f"[S3 Bucket] {identifier}"
                pr_body = f"""## S3 Bucket Configuration

**Bucket Identifier:** `{identifier}`
**Environment:** {environment}
**Region:** {region}
**Product:** {product_name}

### File Path
`{file_path}`

### Changes
- Created new S3 bucket configuration for `{identifier}`
- Infrastructure managed via Terragrunt
- Identifier auto-extracted from directory name: `{identifier_sanitized}`

### Dependencies
- Requires `regional_bootstrap` module at `../../regional_bootstrap`

### Deployment
Merge this PR to trigger GitOps workflow → Terragrunt Apply → S3 Bucket Creation

---
*Generated by {settings.app_name}*"""
            elif resource_type_folder in ['sqs', 'sqs-queue', 'sqs_queue']:
                # SQS Queue PR
                pr_title = f"[SQS Queue] {identifier}"
                pr_body = f"""## SQS Queue Configuration

**Queue Identifier:** `{identifier}`
**Environment:** {environment}
**Region:** {region}
**Product:** {product_name}
**FIFO Queue:** {fifo_queue}
**Create DLQ:** {create_dlq}

### File Path
`{file_path}`

### Changes
- Created new SQS queue configuration for `{identifier}`
- Infrastructure managed via Terragrunt
- Identifier auto-extracted from directory name: `{identifier_sanitized}`

### Dependencies
- Requires `slack-ops` module at `../../slack-ops`

### Deployment
Merge this PR to trigger GitOps workflow → Terragrunt Apply → SQS Queue Creation

---
*Generated by {settings.app_name}*"""
            else:
                # Default to datadog
                pr_title = f"[Datadog Monitor] {service_name} - {identifier}"
                pr_body = f"""## Datadog Monitor Configuration

**Service:** `{service_name}`
**Identifier:** `{identifier}`
**Environment:** {environment}
**Tenant:** {tenant}

### Changes
- Updated/Created monitor configuration via {settings.app_name}

### Notes
This PR was automatically generated by {settings.app_name}. The GitOps pipeline will handle the Terragrunt apply after PR merge to `{base_branch}`.

---
*Generated by {settings.app_name}*"""

            print(f"\n🔀 Creating pull request to {base_branch} branch...\n")

            pr_result = GitHubIntegration.create_pull_request(
                token=self.github_token,
                base_url=self.github_base_url,
                owner=owner,
                repo=repo,
                head=feature_branch,
                base=base_branch,
                title=pr_title,
                body=pr_body,
                draft=False
            )

            logger.info(f"Successfully created PR #{pr_result['number']}: {pr_result['html_url']}")
            print(f"\n✅ Pull Request created: #{pr_result['number']}\n")
            print(f"🔗 URL: {pr_result['html_url']}\n")

            # STEP 2: CREATE GITOPS WORKFLOW AND LINK ROUTE (for gateway routes only)
            if resource_type_folder == 'gateway' and self.session and self.gitops_workflow_repository:
                try:
                    logger.info("=" * 80)
                    logger.info("🗄️  CREATING GITOPS WORKFLOW TRACKING RECORD")
                    logger.info(f"   PR #{pr_result['number']}")
                    logger.info(f"   Route ID: {saved_route.id}")
                    logger.info("=" * 80)

                    # Create GitOps workflow tracking record
                    workflow_data = make_gitops_workflow_detail(
                        git_repository=github_repository,
                        git_branch=feature_branch,
                        git_commit_sha=result.get("commit_sha"),
                        pr_number=pr_result.get("number"),
                        pr_url=pr_result.get("html_url"),
                        workflow_name=f"Kong Route: {api_name} - {method} {route}"
                    )

                    workflow = await self.gitops_workflow_repository.create(**workflow_data)
                    logger.info(f"✅ GitOps workflow created: ID={workflow.id}, Code={workflow.code}")

                    # Link route to workflow
                    await self.kong_route_repository.link_to_gitops_workflow(
                        route_ids=[saved_route.id],
                        workflow_id=workflow.id
                    )
                    logger.info(f"✅ Route linked to workflow")

                    # Update creation_status to PR_CREATED
                    await self.kong_route_repository.update_creation_status(
                        route_id=saved_route.id,
                        status=DeploymentStatusEnum.PR_CREATED,
                        updated_by=None  # Could be extracted from JWT in future
                    )
                    logger.info(f"✅ Route status updated to PR_CREATED")

                    # COMMIT 2: Workflow link and status persisted
                    await self.session.commit()

                    print(f"\n✅ Route tracking configured:\n")
                    print(f"   - Route Code: {saved_route.code}")
                    print(f"   - Workflow: {workflow.code}")
                    print(f"   - Status: PR_CREATED\n")

                except Exception as workflow_error:
                    logger.error(f"Failed to create workflow tracking: {workflow_error}", exc_info=True)
                    # Non-fatal - route and PR exist, just workflow tracking failed
                    print(f"\n⚠️  Warning: Workflow tracking failed (non-fatal)\n")

            # STEP 3: CREATE GITOPS WORKFLOW AND LINK BUCKET (for S3 buckets only)
            if resource_type_folder in ['s3', 's3-bucket', 's3_bucket'] and self.session and self.gitops_workflow_repository:
                try:
                    logger.info("=" * 80)
                    logger.info("🗄️  CREATING GITOPS WORKFLOW TRACKING RECORD FOR S3 BUCKET")
                    logger.info(f"   PR #{pr_result['number']}")
                    logger.info(f"   Bucket ID: {saved_bucket.id}")
                    logger.info("=" * 80)

                    # Create GitOps workflow tracking record
                    workflow_data = make_gitops_workflow_detail(
                        git_repository=github_repository,
                        git_branch=feature_branch,
                        git_commit_sha=result.get("commit_sha"),
                        pr_number=pr_result.get("number"),
                        pr_url=pr_result.get("html_url"),
                        workflow_name=f"S3 Bucket: {identifier}"
                    )

                    workflow = await self.gitops_workflow_repository.create(**workflow_data)
                    logger.info(f"✅ GitOps workflow created: ID={workflow.id}, Code={workflow.code}")

                    # Link bucket to workflow
                    await self.infrastructure_repository.link_to_gitops_workflow(
                        infrastructure_ids=[saved_bucket.id],
                        workflow_id=workflow.id
                    )
                    logger.info(f"✅ Bucket linked to workflow")

                    # Update infra_status to PR_CREATED
                    await self.infrastructure_repository.update_infra_status(
                        infrastructure_id=saved_bucket.id,
                        status=DeploymentStatusEnum.PR_CREATED,
                        updated_by=None  # Could be extracted from JWT in future
                    )
                    logger.info(f"✅ Bucket status updated to PR_CREATED")

                    # COMMIT 2: Workflow link and status persisted
                    await self.session.commit()

                    logger.info(f"=" * 80)
                    logger.info(f"✅ S3 BUCKET WORKFLOW TRACKING COMPLETE (COMMIT 2)")
                    logger.info(f"   Bucket Code: {saved_bucket.code}")
                    logger.info(f"   Workflow Code: {workflow.code}")
                    logger.info(f"   Status: PR_CREATED")
                    logger.info(f"=" * 80)

                    print(f"\n✅ Bucket tracking configured:\n")
                    print(f"   - Bucket Code: {saved_bucket.code}")
                    print(f"   - Workflow: {workflow.code}")
                    print(f"   - Status: PR_CREATED\n")

                except Exception as workflow_error:
                    logger.error(f"Failed to create workflow tracking for S3: {workflow_error}", exc_info=True)
                    # Non-fatal - bucket and PR exist, just workflow tracking failed
                    print(f"\n⚠️  Warning: S3 workflow tracking failed (non-fatal)\n")

            # STEP 3: CREATE GITOPS WORKFLOW AND LINK QUEUE (for SQS queues only)
            if resource_type_folder in ['sqs', 'sqs-queue', 'sqs_queue'] and self.session and self.gitops_workflow_repository:
                try:
                    logger.info("=" * 80)
                    logger.info("🗄️  CREATING GITOPS WORKFLOW TRACKING RECORD FOR SQS QUEUE")
                    logger.info(f"   PR #{pr_result['number']}")
                    logger.info(f"   Queue ID: {saved_queue.id}")
                    logger.info("=" * 80)

                    # Create GitOps workflow tracking record
                    workflow_data = make_gitops_workflow_detail(
                        git_repository=github_repository,
                        git_branch=feature_branch,
                        git_commit_sha=result.get("commit_sha"),
                        pr_number=pr_result.get("number"),
                        pr_url=pr_result.get("html_url"),
                        workflow_name=f"SQS Queue: {identifier}"
                    )

                    workflow = await self.gitops_workflow_repository.create(**workflow_data)
                    logger.info(f"✅ GitOps workflow created: ID={workflow.id}, Code={workflow.code}")

                    # Link queue to workflow
                    await self.infrastructure_repository.link_to_gitops_workflow(
                        infrastructure_ids=[saved_queue.id],
                        workflow_id=workflow.id
                    )
                    logger.info(f"✅ Queue linked to workflow")

                    # Update infra_status to PR_CREATED
                    await self.infrastructure_repository.update_infra_status(
                        infrastructure_id=saved_queue.id,
                        status=DeploymentStatusEnum.PR_CREATED,
                        updated_by=None
                    )
                    logger.info(f"✅ Queue status updated to PR_CREATED")

                    # COMMIT 2: Workflow link and status persisted
                    await self.session.commit()

                    logger.info(f"=" * 80)
                    logger.info(f"✅ SQS QUEUE WORKFLOW TRACKING COMPLETE (COMMIT 2)")
                    logger.info(f"   Queue Code: {saved_queue.code}")
                    logger.info(f"   Workflow Code: {workflow.code}")
                    logger.info(f"   Status: PR_CREATED")
                    logger.info(f"=" * 80)

                    print(f"\n✅ Queue tracking configured:\n")
                    print(f"   - Queue Code: {saved_queue.code}")
                    print(f"   - Workflow: {workflow.code}")
                    print(f"   - Status: PR_CREATED\n")

                except Exception as workflow_error:
                    logger.error(f"Failed to create workflow tracking for SQS: {workflow_error}", exc_info=True)
                    # Non-fatal - queue and PR exist, just workflow tracking failed
                    print(f"\n⚠️  Warning: SQS workflow tracking failed (non-fatal)\n")

            # Return response for PR workflow
            route_code = saved_route.code if resource_type_folder == 'gateway' else None
            response = {
                "success": True,
                "commit_sha": result.get("commit_sha"),
                "file_path": result.get("file_path"),
                "commit_url": result.get("commit_url"),
                "html_url": result.get("html_url"),
                "identifier": identifier,
                "pr_number": pr_result.get("number"),
                "pr_url": pr_result.get("html_url"),
                "pr_state": pr_result.get("state"),
                "pr_base_branch": base_branch,
                "feature_branch": feature_branch,
                "terragrunt_apply_output": None,
                "terraform_outputs": {},
                "message": f"Terragrunt file committed to feature branch and PR #{pr_result.get('number')} created to {base_branch}"
            }

            # Add route_code for gateway routes
            if route_code:
                response["route_code"] = route_code
                response["route_id"] = saved_route.id

            # Add bucket_code for S3 buckets
            if resource_type_folder in ['s3', 's3-bucket', 's3_bucket']:
                response["bucket_code"] = saved_bucket.code
                response["bucket_id"] = saved_bucket.id
                response["bucket_status"] = saved_bucket.infra_status.value

            # Add queue_code for SQS queues
            if resource_type_folder in ['sqs', 'sqs-queue', 'sqs_queue']:
                response["queue_code"] = saved_queue.code
                response["queue_id"] = saved_queue.id
                response["queue_status"] = saved_queue.infra_status.value

            # Insert PR message to chat (non-fatal) - only for S3, SQS, and Kong Gateway
            if resource_type_folder in ['s3', 's3-bucket', 's3_bucket', 'sqs', 'sqs-queue', 'sqs_queue', 'gateway']:
                await self._insert_pr_message_to_chat(
                    tenant_code=tenant,
                    user_code=user_code,
                    pr_url=pr_result.get("html_url"),
                    pr_number=pr_result.get("number"),
                    identifier=identifier,
                    resource_type=resource_type_folder,
                    infra_vendor=infra_vendor,
                    product_code=product_code,
                    resource_group_code=resource_group_code,
                    service_code=service_code,
                    environment=environment
                )

            return response

        # Direct Workflow: Clone, apply, and push to configured branch
        with tempfile.TemporaryDirectory() as temp_dir:
            logger.info(f"Cloning repository {github_repository} to get latest code")

            # Clone the repository (gets the latest code from the branch)
            # Convert API URL to Git URL: api.github.com -> github.com
            git_host = self.github_base_url.replace('https://api.github.com', 'https://github.com').replace('https://', '')
            clone_url = f"https://{self.github_token}@{git_host}/{owner}/{repo}.git"

            logger.info(f"Cloning from: https://***@{git_host}/{owner}/{repo}.git")

            clone_result = subprocess.run(
                ["git", "clone", "-b", branch_name, clone_url, temp_dir],
                capture_output=True,
                text=True
            )

            if clone_result.returncode != 0:
                logger.error(f"Git clone failed: {clone_result.stderr}")
                raise Exception(f"Failed to clone repository: {clone_result.stderr}")

            logger.info("Successfully cloned repository with latest code")

            # Debug: Check what was cloned
            import subprocess as sp
            ls_result = sp.run(["ls", "-la", temp_dir], capture_output=True, text=True)
            logger.info(f"Cloned directory contents: {ls_result.stdout}")

            layers_path = os.path.join(temp_dir, "layers")
            logger.info(f"Layers directory exists: {os.path.exists(layers_path)}")

            # Step 12: Write the terragrunt file to the cloned repo
            full_file_path = os.path.join(temp_dir, file_path)
            os.makedirs(os.path.dirname(full_file_path), exist_ok=True)

            with open(full_file_path, 'w') as f:
                f.write(terragrunt_content)

            logger.info(f"Written terragrunt file to {full_file_path}")

            # Step 13: Check if parent terragrunt configuration exists
            # File structures:
            # - AWS: .../region/aws/resource_type/identifier/terragrunt.hcl -> parent at .../region/terragrunt.hcl
            # - Datadog: .../version/datadog/monitor/resource_type_ref/identifier/terragrunt.hcl -> parent at .../version/terragrunt.hcl
            terragrunt_dir = os.path.dirname(full_file_path)  # .../identifier/

            if provider == 'datadog':
                # Datadog: identifier -> resource_type_ref -> monitor -> datadog -> version
                resource_type_ref_dir = os.path.dirname(terragrunt_dir)  # .../resource_type_ref/
                monitor_dir = os.path.dirname(resource_type_ref_dir)      # .../monitor/
                datadog_dir = os.path.dirname(monitor_dir)                # .../datadog/
                parent_dir = os.path.dirname(datadog_dir)                 # .../version/
            else:
                # AWS: identifier -> resource_type -> aws -> region
                resource_type_dir = os.path.dirname(terragrunt_dir)       # .../resource_type/
                aws_dir = os.path.dirname(resource_type_dir)              # .../aws/
                parent_dir = os.path.dirname(aws_dir)                     # .../region/

            parent_terragrunt = os.path.join(parent_dir, "terragrunt.hcl")

            apply_result = None
            terraform_outputs = {}

            # Direct workflow: Run terragrunt apply
            if os.path.exists(parent_terragrunt):
                logger.info(f"Parent terragrunt.hcl found, running terragrunt apply")

                # If existing monitor ID provided, import it into Terraform state first
                if existing_monitor_id:
                    logger.info(f"Importing existing monitor {existing_monitor_id} into Terraform state")
                    print(f"\n📥 Importing existing monitor {existing_monitor_id} into Terraform state...\n")
                    self._import_existing_resource(terragrunt_dir, "datadog_monitor.this", existing_monitor_id)
                    logger.info(f"Successfully imported monitor {existing_monitor_id}")

                # Run terragrunt apply in the directory containing the file
                apply_result = self._run_terragrunt_apply(terragrunt_dir)
                logger.info(f"Terragrunt apply successful: {apply_result['message']}")

                # Extract Terraform outputs (e.g., monitor_id for Datadog)
                terraform_outputs = self._extract_terraform_outputs(terragrunt_dir)
                if terraform_outputs:
                    logger.info(f"Extracted Terraform outputs: {terraform_outputs}")
            else:
                logger.warning(
                    f"Skipping terragrunt apply: Parent terragrunt.hcl not found at {parent_terragrunt}"
                )
                apply_result = {
                    "success": False,
                    "output": "",
                    "message": "Skipped: Parent terragrunt.hcl not found"
                }

            # Step 15: After successful apply, read the file (in case terragrunt modified it)
            with open(full_file_path, 'r') as f:
                final_content = f.read()

        # Step 16: Push the file to GitHub using GitHub API (direct commit workflow)
        logger.info(f"Pushing terragrunt file to {github_repository}/{file_path} on branch {branch_name}")

        result = GitHubIntegration.update_or_create_file(
            token=self.github_token,
            base_url=self.github_base_url,
            owner=owner,
            repo=repo,
            branch=branch_name,
            file_path=file_path,
            content=final_content,
            message=commit_message
        )

        logger.info(
            f"Successfully applied and committed terragrunt file: {result['file_path']} "
            f"with commit SHA: {result['commit_sha']}"
        )

        # Step 17: Transform response
        return {
            "success": True,
            "commit_sha": result.get("commit_sha"),
            "file_path": result.get("file_path"),
            "commit_url": result.get("commit_url"),
            "html_url": result.get("html_url"),
            "identifier": identifier,
            "terragrunt_apply_output": apply_result.get("output") if apply_result else None,
            "terraform_outputs": terraform_outputs,
            "message": f"Terragrunt file successfully applied and committed to {result.get('file_path')}"
        }

    async def commit_multiple_terragrunt_files_batch(
        self,
        files_data: list,
        github_repository: str,
        environment: str,
        tenant: str,
        product_name: str = None,
        region: str = None,
        feature_branch_name: str = None
    ) -> Dict[str, Any]:
        """
        Commit multiple terragrunt files in a single PR (batch operation).
        Creates one feature branch, one commit with all files, and one PR.

        This method is used for bulk alert creation to avoid creating N PRs for N alerts.

        Args:
            files_data: List of dicts containing:
                - terragrunt_content: HCL content
                - service: Service object (for path construction)
                - service_code: Service code (e.g., "payment-api")
                - service_name: Service display name (e.g., "Payment API")
                - resource_type_ref: Infrastructure type (e.g., "sqs")
                - identifier: Monitor identifier
                - existing_monitor_id: Optional monitor ID for updates
            github_repository: GitHub repository in format "owner/repo"
            environment: Environment name (dev/staging/prod) - used as base branch
            tenant: Tenant code
            product_name: Application/product name for path construction
            region: Service region for path construction
            feature_branch_name: Optional custom branch name

        Returns:
            Dict with PR information and file statuses
        """
        import time

        logger.info(f"Starting batch PR creation for {len(files_data)} files")

        # Step 1: Parse repository details
        try:
            owner, repo = github_repository.split('/')
        except ValueError:
            raise ValueError(f"Invalid repository format: {github_repository}. Expected format: 'owner/repo'")

        # Normalize environment for branch names (staging -> stage)
        base_branch = self._normalize_environment_for_path(environment)
        logger.info(f"Environment '{environment}' normalized to '{base_branch}' for branch operations")

        # Step 2: Generate feature branch name if not provided
        if not feature_branch_name:
            timestamp = int(time.time())
            feature_branch_name = f"bulk-datadog-monitors-{tenant}-{base_branch}-{timestamp}"

        logger.info(f"Feature branch: {feature_branch_name}, Base branch: {base_branch}")

        # Step 3: Create feature branch from base (environment branch)
        logger.info(f"Creating feature branch {feature_branch_name} from {base_branch}")

        branch_result = GitHubIntegration.create_branch(
            token=self.github_token,
            base_url=self.github_base_url,
            owner=owner,
            repo=repo,
            branch_name=feature_branch_name,
            from_branch=base_branch
        )

        if not branch_result["success"]:
            raise Exception(f"Failed to create feature branch: {branch_result.get('message')}")

        logger.info(f"Feature branch created successfully")

        # Step 4: Prepare all files for commit
        # First, group alerts by file path (service_code) since multiple alerts go to same file
        files_to_commit = []
        file_statuses = []
        version_index = settings.infra_version_index  # e.g., "01"

        # Group files_data by service_code
        from collections import defaultdict
        alerts_by_service = defaultdict(list)

        for file_data in files_data:
            service_code = file_data["service_code"]
            alerts_by_service[service_code].append(file_data)

        logger.info(f"Grouped {len(files_data)} alerts into {len(alerts_by_service)} service files")

        # Process each service file (may contain multiple alerts)
        for service_code, service_alerts in alerts_by_service.items():
            try:
                logger.info(f"Processing service '{service_code}' with {len(service_alerts)} alerts")

                # Get service info from first alert (all alerts in group have same service)
                first_alert = service_alerts[0]
                service_name = first_alert["service_name"]

                # Determine file path - match single alert structure for consistency
                # Path format: environment/{product}-{env}-{version}/{region}/services/{service_name}/terragrunt.hcl
                if product_name and region:
                    # Sanitize names (match single alert pattern)
                    import re
                    product_name_sanitized = re.sub(r'[\s_-]+', '-', product_name.strip()).strip('-').lower()
                    service_name_sanitized = re.sub(r'[\s_-]+', '-', service_name.strip()).strip('-').lower()
                    env_sanitized = self._normalize_environment_for_path(environment)  # staging -> stage
                    region_sanitized = self._normalize_region_for_path(region)  # aws-ap-south-1 -> ap-south-1

                    file_path = f"environment/{product_name_sanitized}-{env_sanitized}-{version_index}/{region_sanitized}/services/{service_name_sanitized}/terragrunt.hcl"
                    logger.info(f"Using PR workflow path structure: {file_path}")
                else:
                    # Fallback to old structure if product_name or region missing
                    logger.warning(f"Missing product_name or region, using fallback path structure")
                    env_sanitized = self._normalize_environment_for_path(environment)  # staging -> stage
                    file_path = f"tenant/{tenant}/{env_sanitized}/{version_index}/datadog/monitor/{service_code}/terragrunt.hcl"

                # Check if file exists on base branch
                existing_file = GitHubIntegration.get_file_content(
                    token=self.github_token,
                    base_url=self.github_base_url,
                    owner=owner,
                    repo=repo,
                    file_path=file_path,
                    branch=base_branch
                )

                # Start with existing monitors or empty list
                if existing_file["exists"]:
                    logger.info(f"File exists, merging with existing monitors")
                    existing_content = existing_file["content"]

                    # Extract existing monitors
                    try:
                        monitors_list_content = self._extract_monitors_list_content(existing_content)
                        monitor_blocks = self._extract_monitor_blocks(monitors_list_content)
                    except Exception as e:
                        logger.warning(f"Failed to parse existing monitors, treating as new file: {e}")
                        monitor_blocks = []
                else:
                    logger.info(f"Creating new file for service {service_code}")
                    monitor_blocks = []

                # Process each alert for this service
                for alert_data in service_alerts:
                    identifier = alert_data["identifier"]
                    terragrunt_content = alert_data["terragrunt_content"]

                    # Find if this monitor already exists (by identifier)
                    found = False
                    for i, block in enumerate(monitor_blocks):
                        if f'identifier = "{identifier}"' in block:
                            # Replace existing monitor
                            monitor_blocks[i] = terragrunt_content
                            found = True
                            logger.info(f"Replacing existing monitor {identifier}")
                            file_statuses.append({"identifier": identifier, "status": "updated"})
                            break

                    if not found:
                        # Append new monitor
                        monitor_blocks.append(terragrunt_content)
                        logger.info(f"Appending new monitor {identifier}")
                        file_statuses.append({"identifier": identifier, "status": "created"})

                # Build final content with all monitors for this service
                monitors_list = ",\n".join(monitor_blocks)
                final_content = self._render_list_template(monitors_list)

                # Add to files to commit (ONE entry per service file)
                files_to_commit.append({
                    "path": file_path,
                    "content": final_content
                })

                logger.info(f"Prepared file {file_path} with {len(monitor_blocks)} monitors")

            except Exception as e:
                error_msg = str(e)[:200]
                logger.error(f"Failed to prepare file for service {service_code}: {error_msg}")
                # Mark all alerts for this service as failed
                for alert_data in service_alerts:
                    file_statuses.append({"identifier": alert_data["identifier"], "status": "failed", "error": error_msg})
                continue

        if not files_to_commit:
            raise Exception("No files to commit - all preparations failed")

        # Step 5: Create single commit with all files
        logger.info(f"Creating commit with {len(files_to_commit)} files")

        # Determine service name(s) for commit message
        if len(alerts_by_service) == 1:
            # Single service - use service name
            service_name = list(alerts_by_service.values())[0][0]["service_name"]
            commit_message = f"[Datadog Monitors] {service_name} - alert policies update\n\nAdded/Updated {len(files_to_commit)} monitor file(s).\n\nGenerated by ObsTool"
        else:
            # Multiple services - use generic message
            commit_message = f"[Datadog Monitors] Bulk update for {len(alerts_by_service)} services\n\nAdded/Updated {len(files_to_commit)} monitor files.\n\nGenerated by ObsTool"

        commit_result = GitHubIntegration.commit_multiple_files(
            token=self.github_token,
            base_url=self.github_base_url,
            owner=owner,
            repo=repo,
            branch=feature_branch_name,
            files=files_to_commit,
            message=commit_message
        )

        if not commit_result["success"]:
            raise Exception(f"Failed to commit files: {commit_result.get('message')}")

        logger.info(f"Commit created successfully: {commit_result.get('commit_sha')}")

        # Step 6: Create PR from feature branch to environment branch
        logger.info(f"Creating PR from {feature_branch_name} to {base_branch}")

        # Determine PR title based on number of services
        if len(alerts_by_service) == 1:
            # Single service - use service name
            service_name = list(alerts_by_service.values())[0][0]["service_name"]
            pr_title = f"[Datadog Monitors] {service_name} - alert policies update"
        else:
            # Multiple services - use generic message
            pr_title = f"[Datadog Monitors] Bulk update for {len(alerts_by_service)} services"

        # Build PR body with file details
        if len(alerts_by_service) == 1:
            # Single service
            service_name = list(alerts_by_service.values())[0][0]["service_name"]
            pr_body = f"""## Datadog Monitor Alert Policies Update

**Service:** {service_name}
**Environment:** {environment}
**Total Monitors:** {len([s for s in file_statuses if s["status"] in ["created", "updated"]])}

### Changes:
"""
        else:
            # Multiple services
            pr_body = f"""## Datadog Monitor Bulk Update

**Services:** {len(alerts_by_service)} service(s)
**Environment:** {environment}
**Total Monitors:** {len([s for s in file_statuses if s["status"] in ["created", "updated"]])}

### Changes:
"""

        for status in file_statuses:
            if status["status"] in ["created", "updated"]:
                pr_body += f"- [{status['status'].upper()}] `{status['identifier']}`\n"

        pr_body += f"\n---\nGenerated by ObsTool | Commit: {commit_result.get('commit_sha')[:7]}"

        print(f"\n🔀 Creating pull request to {base_branch} branch...\n")
        pr_result = GitHubIntegration.create_pull_request(
            token=self.github_token,
            base_url=self.github_base_url,
            owner=owner,
            repo=repo,
            head=feature_branch_name,
            base=base_branch,
            title=pr_title,
            body=pr_body,
            draft=False
        )

        logger.info(f"Successfully created PR #{pr_result['number']}: {pr_result['html_url']}")
        print(f"\n✅ Pull Request created: #{pr_result['number']}\n")
        print(f"🔗 URL: {pr_result['html_url']}\n")

        if not pr_result["success"]:
            raise Exception(f"Failed to create PR: {pr_result.get('message')}")

        logger.info(f"PR created successfully: #{pr_result.get('number')}")

        # Step 7: Return result
        return {
            "success": True,
            "pr_number": pr_result.get("number"),
            "pr_url": pr_result.get("html_url"),
            "pr_api_url": pr_result.get("url"),
            "feature_branch": feature_branch_name,
            "base_branch": base_branch,
            "files_committed": len(files_to_commit),
            "file_statuses": file_statuses,
            "commit_sha": commit_result.get("commit_sha"),
            "message": f"Successfully created PR #{pr_result.get('number')} with {len(files_to_commit)} files"
        }

    def _render_list_template(self, monitors_list: str) -> str:
        """
        Render the list-based terragrunt template with monitors.

        Args:
            monitors_list: Comma-separated monitor blocks

        Returns:
            Complete terragrunt.hcl file content
        """
        # Read template file
        import os
        # Go up three levels: services/ -> app/ -> obs_tool/
        template_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "templates",
            "terragrunt",
            "datadog",
            "monitor",
            "terragrunt_list.hcl"
        )

        try:
            logger.info(f"Loading template from: {template_path}")
            with open(template_path, 'r') as f:
                template = f.read()

            logger.info(f"Template loaded successfully ({len(template)} characters)")
            # Replace placeholder with monitors list
            rendered = template.replace("${monitors_list}", monitors_list)
            logger.info(f"Template rendered with {monitors_list.count(',')} monitors")
            return rendered

        except FileNotFoundError as e:
            logger.error(f"Template file not found: {template_path}")
            logger.error(f"FileNotFoundError: {e}")
            # Fallback: create simple structure
            logger.warning("Using fallback template structure")
            return f"""include "root" {{
  path = find_in_parent_folders()
}}

inputs = {{
  monitors = [
{monitors_list}
  ]
}}
"""
        except Exception as e:
            logger.error(f"Error loading template: {type(e).__name__}: {e}")
            # Fallback for any other errors
            logger.warning("Using fallback template structure due to error")
            return f"""include "root" {{
  path = find_in_parent_folders()
}}

inputs = {{
  monitors = [
{monitors_list}
  ]
}}
"""
