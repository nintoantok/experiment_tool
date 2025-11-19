"""
Kong Route Configuration Validator

Domain-level validation for Kong Gateway route configurations.
Implements business rules and format validation for route parameters.
"""

import re
from typing import Optional
from app.core.enum import HttpMethodEnum


class KongRouteValidationError(ValueError):
    """Custom exception for Kong route validation errors"""

    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


class KongRouteValidator:
    """Validator for Kong Gateway route configuration business rules"""

    # Kong route path regex patterns
    ROUTE_PATH_REGEX_PATTERN = r'^~/.+\$$'  # Regex routes: ~/pattern$
    ROUTE_PATH_EXACT_PATTERN = r'^/.+\$$'   # Exact routes: /path$
    ROUTE_PATH_PREFIX_PATTERN = r'^/.+$'    # Prefix routes: /path

    # API name pattern (alphanumeric, hyphens, underscores)
    API_NAME_PATTERN = r'^[a-zA-Z0-9_-]+$'

    @staticmethod
    def validate_http_method(method: str) -> None:
        """
        Validate HTTP method is one of the allowed values.

        Args:
            method: HTTP method string

        Raises:
            KongRouteValidationError: If method is invalid

        Example:
            >>> KongRouteValidator.validate_http_method("GET")  # Valid
            >>> KongRouteValidator.validate_http_method("INVALID")  # Raises error
        """
        errors: list[str] = []

        if not method or not method.strip():
            errors.append("HTTP method cannot be empty")
        else:
            method_upper = method.strip().upper()
            valid_methods = [m.value for m in HttpMethodEnum]

            if method_upper not in valid_methods:
                errors.append(
                    f"HTTP method '{method}' is not valid. "
                    f"Must be one of: {', '.join(valid_methods)}"
                )

        if errors:
            raise KongRouteValidationError(errors)

    @staticmethod
    def validate_route_path(route_path: str) -> None:
        """
        Validate Kong route path format.

        Kong route paths can be:
        - Regex routes: ~/api/v1/users$ (starts with ~/, ends with $)
        - Exact routes: /api/v1/users$ (starts with /, ends with $)
        - Prefix routes: /api/v1 (starts with /)

        Args:
            route_path: Kong route pattern

        Raises:
            KongRouteValidationError: If route path format is invalid

        Example:
            >>> KongRouteValidator.validate_route_path("~/api/v1/users$")  # Valid regex route
            >>> KongRouteValidator.validate_route_path("/api/v1/users$")  # Valid exact route
            >>> KongRouteValidator.validate_route_path("/api/v1")  # Valid prefix route
            >>> KongRouteValidator.validate_route_path("bad format")  # Raises error
        """
        errors: list[str] = []

        if not route_path or not route_path.strip():
            errors.append("Route path cannot be empty")
        else:
            route_path = route_path.strip()

            # Check if it matches any valid pattern
            is_regex = re.match(KongRouteValidator.ROUTE_PATH_REGEX_PATTERN, route_path)
            is_exact = re.match(KongRouteValidator.ROUTE_PATH_EXACT_PATTERN, route_path)
            is_prefix = re.match(KongRouteValidator.ROUTE_PATH_PREFIX_PATTERN, route_path)

            if not (is_regex or is_exact or is_prefix):
                errors.append(
                    f"Route path '{route_path}' format is invalid. "
                    "Must start with '/' or '~/' and optionally end with '$'"
                )

            # Length validation
            if len(route_path) > 500:
                errors.append("Route path cannot exceed 500 characters")

            # Check for invalid characters (whitespace)
            if any(char in route_path for char in [' ', '\t', '\n']):
                errors.append("Route path cannot contain whitespace characters")

        if errors:
            raise KongRouteValidationError(errors)

    @staticmethod
    def validate_api_name(api_name: str) -> None:
        """
        Validate API name format.

        API name should:
        - Be alphanumeric with hyphens/underscores
        - Not exceed 100 characters
        - Not be empty

        Args:
            api_name: API identifier

        Raises:
            KongRouteValidationError: If API name format is invalid

        Example:
            >>> KongRouteValidator.validate_api_name("user_api")  # Valid
            >>> KongRouteValidator.validate_api_name("user-api")  # Valid
            >>> KongRouteValidator.validate_api_name("user api")  # Raises error (space)
            >>> KongRouteValidator.validate_api_name("user@api")  # Raises error (@ symbol)
        """
        errors: list[str] = []

        if not api_name or not api_name.strip():
            errors.append("API name cannot be empty")
        else:
            api_name = api_name.strip()

            # Length validation
            if len(api_name) > 100:
                errors.append("API name cannot exceed 100 characters")

            # Format validation
            if not re.match(KongRouteValidator.API_NAME_PATTERN, api_name):
                errors.append(
                    f"API name '{api_name}' format is invalid. "
                    "Must contain only alphanumeric characters, hyphens, and underscores"
                )

        if errors:
            raise KongRouteValidationError(errors)

    @staticmethod
    def validate_create_route_request(
        api_name: str,
        http_method: str,
        route_path: str,
        product_name: Optional[str] = None,
        region: Optional[str] = None
    ) -> None:
        """
        Validate complete create route request.

        Performs all validations and accumulates errors.

        Args:
            api_name: API identifier in kong_configs
            http_method: HTTP method (GET, POST, etc.)
            route_path: Kong route pattern
            product_name: Product name (optional)
            region: Region (optional)

        Raises:
            KongRouteValidationError: If any validation fails

        Example:
            >>> KongRouteValidator.validate_create_route_request(
            ...     api_name="user_api",
            ...     http_method="GET",
            ...     route_path="~/api/v1/users$",
            ...     product_name="myapp",
            ...     region="ap-south-1"
            ... )  # All valid - no error
        """
        errors: list[str] = []

        # Validate each field and accumulate errors
        try:
            KongRouteValidator.validate_api_name(api_name)
        except KongRouteValidationError as e:
            errors.extend(e.errors)

        try:
            KongRouteValidator.validate_http_method(http_method)
        except KongRouteValidationError as e:
            errors.extend(e.errors)

        try:
            KongRouteValidator.validate_route_path(route_path)
        except KongRouteValidationError as e:
            errors.extend(e.errors)

        # Product name and region validation (if provided)
        if product_name is not None:
            if not product_name.strip():
                errors.append("Product name cannot be empty if provided")
            elif len(product_name) > 100:
                errors.append("Product name cannot exceed 100 characters")

        if region is not None:
            if not region.strip():
                errors.append("Region cannot be empty if provided")
            elif len(region) > 50:
                errors.append("Region cannot exceed 50 characters")

        if errors:
            raise KongRouteValidationError(errors)
