# AWS Pipeline Integration Tests

## Overview

This directory contains **real integration tests** that create actual AWS resources to verify the pipeline creation functionality.

⚠️ **WARNING**: These tests create real AWS resources and may incur costs!

---

## What Gets Created

These tests create the following AWS resources:

1. **ECR Repositories** (tagged with `test-obstool-*`)
   - Cost: Free for first 500MB of storage per month

2. **IAM Roles** (named `ObsToolTest_*`)
   - Cost: Free

3. **IAM Policies** (inline policies attached to test roles)
   - Cost: Free

4. **OIDC Providers** (GitHub OIDC provider - reusable)
   - Cost: Free

**Total Expected Cost**: $0 if tests complete successfully and clean up

---

## Prerequisites

### 1. AWS Credentials

**Option A: EC2/ECS with IAM Role** (Recommended)
- Backend running on EC2/ECS with attached IAM role
- No configuration needed

**Option B: AWS Access Keys** (Development)
```bash
export AWS_ACCESS_KEY_ID="your_access_key"
export AWS_SECRET_ACCESS_KEY="your_secret_key"
export AWS_REGION="us-east-1"
```

### 2. Required IAM Permissions

Your AWS credentials must have the following permissions:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "ecr:CreateRepository",
                "ecr:DeleteRepository",
                "ecr:DescribeRepositories",
                "ecr:PutLifecyclePolicy",
                "ecr:GetLifecyclePolicy",
                "iam:CreateRole",
                "iam:DeleteRole",
                "iam:GetRole",
                "iam:AttachRolePolicy",
                "iam:DetachRolePolicy",
                "iam:PutRolePolicy",
                "iam:DeleteRolePolicy",
                "iam:ListAttachedRolePolicies",
                "iam:ListRolePolicies",
                "iam:GetRolePolicy",
                "iam:CreateOpenIDConnectProvider",
                "iam:GetOpenIDConnectProvider",
                "sts:GetCallerIdentity"
            ],
            "Resource": "*"
        }
    ]
}
```

### 3. Enable Integration Tests

Set environment variable to enable tests:
```bash
export RUN_AWS_INTEGRATION_TESTS=true
```

---

## Running the Tests

### Run All Integration Tests
```bash
cd /Users/aslam/Desktop/RGB/ObsTool/obs_tool_backend
source venv/bin/activate
export RUN_AWS_INTEGRATION_TESTS=true
pytest tests/integration/test_aws_pipeline_integration.py -v
```

### Run Specific Test Class
```bash
# Test only ECR operations
pytest tests/integration/test_aws_pipeline_integration.py::TestAWSECRIntegration -v

# Test only IAM/OIDC operations
pytest tests/integration/test_aws_pipeline_integration.py::TestAWSGitHubOIDCIntegration -v

# Test end-to-end flow
pytest tests/integration/test_aws_pipeline_integration.py::TestAWSIntegrationEndToEnd -v
```

### Run with Detailed Output
```bash
pytest tests/integration/test_aws_pipeline_integration.py -v -s
```
The `-s` flag shows print statements (helpful to see resource creation progress)

---

## Test Coverage

### `TestAWSECRIntegration`
✅ Creates real ECR repository
✅ Handles duplicate repository creation
✅ Verifies lifecycle policy is applied

### `TestAWSGitHubOIDCIntegration`
✅ Creates/gets GitHub OIDC provider
✅ Creates IAM role with correct trust policy
✅ Attaches required policies (ECR, ECS, EC2, Logs)
✅ Handles duplicate role creation

### `TestAWSIntegrationEndToEnd`
✅ Full pipeline resource creation flow:
  1. ECR repository creation
  2. GitHub OIDC provider setup
  3. IAM role creation
  4. Resource cleanup

---

## Cleanup

### Automatic Cleanup
Tests use `try/finally` blocks to clean up resources even if tests fail.

### Manual Cleanup (if needed)

If tests crash and don't clean up, manually delete resources:

**Delete ECR Repositories:**
```bash
aws ecr describe-repositories --query 'repositories[?starts_with(repositoryName, `test-obstool-`)].repositoryName' --output text | \
xargs -I {} aws ecr delete-repository --repository-name {} --force
```

**Delete IAM Roles:**
```bash
# List test roles
aws iam list-roles --query 'Roles[?starts_with(RoleName, `ObsToolTest_`)].RoleName' --output text

# Delete each role (requires detaching policies first)
aws iam list-attached-role-policies --role-name ObsToolTest_XXX
aws iam detach-role-policy --role-name ObsToolTest_XXX --policy-arn arn:...
aws iam list-role-policies --role-name ObsToolTest_XXX
aws iam delete-role-policy --role-name ObsToolTest_XXX --policy-name GitHubActionsDeploymentPolicy
aws iam delete-role --role-name ObsToolTest_XXX
```

**GitHub OIDC Provider:**
The OIDC provider is reusable and should be kept (it's used by real pipelines too).

---

## Troubleshooting

### Tests Skipped
```
SKIPPED: AWS integration tests disabled
```
**Solution:** Set `export RUN_AWS_INTEGRATION_TESTS=true`

### Permission Denied
```
AccessDeniedException: User is not authorized to perform: ecr:CreateRepository
```
**Solution:** Add required IAM permissions to your AWS credentials

### Cleanup Failures
```
⚠️  Failed to cleanup ECR repository: ...
```
**Solution:** Resources will persist. Use manual cleanup commands above.

### Region Not Found
```
Could not connect to the endpoint URL
```
**Solution:** Set correct region `export AWS_REGION=us-east-1`

---

## CI/CD Integration

### GitHub Actions Example
```yaml
name: Integration Tests

on: [push, pull_request]

jobs:
  aws-integration:
    runs-on: ubuntu-latest
    permissions:
      id-token: write
      contents: read

    steps:
      - uses: actions/checkout@v4

      - name: Configure AWS credentials
        uses: aws-actions/configure-aws-credentials@v5.1.0
        with:
          role-to-assume: arn:aws:iam::123456789012:role/GitHubActionsTestRole
          aws-region: us-east-1

      - name: Run Integration Tests
        env:
          RUN_AWS_INTEGRATION_TESTS: true
        run: |
          source venv/bin/activate
          pytest tests/integration/test_aws_pipeline_integration.py -v
```

---

## Cost Monitoring

**Expected Costs:**
- ECR storage: $0 (tests clean up immediately)
- IAM resources: $0 (always free)
- API calls: $0 (within free tier)

**To Monitor:**
1. AWS Cost Explorer → Filter by tag "ManagedBy=ObsToolTest"
2. CloudWatch billing alarms for unexpected charges
3. Check for orphaned ECR repos: `aws ecr describe-repositories --query 'repositories[?starts_with(repositoryName, `test-obstool-`)]'`

---

## Unit Tests vs Integration Tests

| Aspect | Unit Tests | Integration Tests |
|--------|-----------|-------------------|
| **Location** | `tests/unit/test_aws_integration_pipeline.py` | `tests/integration/test_aws_pipeline_integration.py` |
| **AWS Calls** | Mocked with `moto` | Real AWS API calls |
| **Speed** | Fast (~3 seconds) | Slower (~30 seconds) |
| **Cost** | Free | Potentially $0 |
| **Credentials** | Not required | Required |
| **When to Run** | Every commit | Before deployment |
| **CI/CD** | Always run | Optional (manual or scheduled) |

---

## Best Practices

1. ✅ **Always run unit tests first** before integration tests
2. ✅ **Use unique names** with timestamps to avoid conflicts
3. ✅ **Tag all resources** with "ManagedBy=ObsToolTest"
4. ✅ **Clean up in `finally` blocks** to prevent orphaned resources
5. ✅ **Monitor costs** even though they should be $0
6. ✅ **Limit to test account** - don't run in production AWS account
7. ✅ **Use CI/CD** to run automatically before deployments

---

## Support

If you encounter issues:
1. Check AWS CloudTrail for detailed error logs
2. Verify IAM permissions
3. Check AWS service quotas (limits on roles, repos, etc.)
4. Review test output with `-v -s` flags for detailed logs
