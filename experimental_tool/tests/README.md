# ObsTool Monitor API - Test Suite

## Overview

Comprehensive test suite for the Create Service API endpoint and related components.

## Test Structure

```
tests/
├── __init__.py
├── conftest.py              # Shared fixtures and configuration
├── pytest.ini               # Pytest configuration
├── unit/                    # Unit tests (isolated components)
│   ├── test_services_factory.py
│   └── test_services_validators.py
└── integration/             # Integration tests (full API endpoints)
    └── test_create_service_endpoint.py
```

## Running Tests

### Run All Tests
```bash
source venv/bin/activate
pytest tests/ -v
```

### Run Unit Tests Only
```bash
pytest tests/unit/ -v
```

### Run Integration Tests Only
```bash
pytest tests/integration/ -v
```

### Run with Coverage
```bash
pytest tests/ --cov=app --cov-report=html
```

## Test Results

### Unit Tests: ✅ 23/23 PASSED

#### Factory Tests (6 tests)
- ✅ test_make_service_with_api_type
- ✅ test_make_service_with_background_service_type
- ✅ test_make_service_without_description
- ✅ test_make_service_generates_unique_codes
- ✅ test_make_service_with_inactive_status
- ✅ test_make_service_contains_all_required_fields

#### Validator Tests (17 tests)
**Service Name Validation:**
- ✅ test_valid_service_name
- ✅ test_empty_service_name_raises_error
- ✅ test_whitespace_only_service_name_raises_error
- ✅ test_service_name_exceeds_max_length_raises_error
- ✅ test_service_name_at_max_length_passes

**Resource Group Code Validation:**
- ✅ test_valid_resource_group_code
- ✅ test_empty_resource_group_code_raises_error
- ✅ test_whitespace_only_resource_group_code_raises_error

**Service Type Validation:**
- ✅ test_valid_api_service_type
- ✅ test_valid_background_service_type

**Composite Request Validation:**
- ✅ test_valid_create_service_request
- ✅ test_invalid_tenant_code_raises_error
- ✅ test_invalid_application_code_raises_error
- ✅ test_invalid_resource_group_code_raises_error
- ✅ test_invalid_service_name_raises_error
- ✅ test_multiple_validation_errors_accumulated
- ✅ test_validation_error_has_errors_list

### Integration Tests: 7/12 PASSED (Validation Tests)

**Successful Validation Tests:**
- ✅ test_create_service_missing_required_field
- ✅ test_create_service_empty_tenant_code
- ✅ test_create_service_empty_service_name
- ✅ test_create_service_invalid_service_type
- ✅ test_create_service_nonexistent_application
- ✅ test_create_service_nonexistent_resource_group
- ✅ test_create_service_long_description

**Database-Dependent Tests (Require Real DB):**
- ⚠️  test_create_service_success_api_type
- ⚠️  test_create_service_success_background_service_type
- ⚠️  test_create_service_without_description
- ⚠️  test_create_service_with_inactive_status
- ⚠️  test_create_service_unique_codes_generated

> **Note:** Integration tests that create actual database records require the database dependency injection to be properly configured. These tests validate the full request/response cycle with real database operations.

## Test Coverage

### Components Tested

1. **Factory Layer** (`app/domain/factories/services_mst_factory.py`)
   - UUID code generation
   - Default value handling
   - Data transformation

2. **Validator Layer** (`app/domain/validators/services_mst_rules.py`)
   - Field-level validation
   - Composite validation
   - Error accumulation
   - Custom exception handling

3. **API Endpoint** (`app/api/v1/endpoints/services.py`)
   - Request validation (Pydantic)
   - Response formatting
   - Error handling (400, 422, 500)
   - HTTP status codes

## Key Test Patterns

### Unit Tests
- **Isolated**: No external dependencies
- **Fast**: Run in milliseconds
- **Focused**: Test single functions/methods

### Integration Tests
- **Full Stack**: Test complete request/response cycle
- **HTTP Client**: Use FastAPI TestClient
- **Real Validations**: Actual Pydantic and domain validators

## Adding New Tests

### Unit Test Template
```python
def test_something():
    # Arrange
    input_data = ...

    # Act
    result = function_to_test(input_data)

    # Assert
    assert result == expected_value
```

### Integration Test Template
```python
@pytest.mark.asyncio
async def test_endpoint(client: AsyncClient):
    # Arrange
    payload = {...}

    # Act
    response = await client.post("/api/v1/endpoint", json=payload)

    # Assert
    assert response.status_code == 200
    assert response.json()["field"] == "value"
```

## Dependencies

- pytest >= 8.4.2
- pytest-asyncio >= 1.2.0
- httpx (for async HTTP client)
- FastAPI testclient

## Continuous Integration

These tests can be integrated into CI/CD pipelines:

```yaml
# Example GitHub Actions
- name: Run Tests
  run: |
    pip install -r requirements.txt
    pytest tests/unit/ -v
```
