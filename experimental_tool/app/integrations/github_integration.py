import requests
import base64
from typing import Dict, Any, List, Optional
import logging

logger = logging.getLogger(__name__)


class GitHubIntegration:
    """Integration class for GitHub API"""

    @staticmethod
    def fetch_user_repositories(
        token: str,
        base_url: str,
        page: int = 1,
        per_page: int = 30
    ) -> Dict[str, Any]:
        """
        Fetch all repositories for the authenticated GitHub user.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL (default: https://api.github.com)
            page: Page number for pagination (default: 1)
            per_page: Number of repositories per page (default: 30, max: 100)

        Returns:
            Dict with repositories list and metadata

        Raises:
            Exception: If API call fails
        """
        url = f"{base_url}/user/repos"

        # Prepare headers
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        # Query parameters
        params = {
            "page": page,
            "per_page": per_page,
            "sort": "updated",  # Sort by last updated
            "direction": "desc"  # Most recent first
        }

        # Make API request
        response = requests.get(url, headers=headers, params=params)

        if response.status_code == 200:
            repositories = response.json()
            return {
                "repositories": repositories,
                "total_count": len(repositories),
                "page": page,
                "per_page": per_page
            }
        elif response.status_code == 401:
            raise Exception("GitHub authentication failed: Invalid or expired token")
        elif response.status_code == 403:
            raise Exception("GitHub API rate limit exceeded or insufficient permissions")
        else:
            error_msg = f"Failed to fetch GitHub repositories: {response.status_code} - {response.text}"
            raise Exception(error_msg)

    @staticmethod
    def fetch_repository_branches(
        token: str,
        base_url: str,
        owner: str,
        repo: str
    ) -> Dict[str, Any]:
        """
        Fetch all branches for a specific GitHub repository.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL (default: https://api.github.com)
            owner: Repository owner (username or organization)
            repo: Repository name

        Returns:
            Dict with branches list and metadata

        Raises:
            Exception: If API call fails
        """
        url = f"{base_url}/repos/{owner}/{repo}/branches"

        # Prepare headers
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        # Make API request
        response = requests.get(url, headers=headers)

        if response.status_code == 200:
            branches = response.json()
            return {
                "branches": branches,
                "total_count": len(branches)
            }
        elif response.status_code == 401:
            raise Exception("GitHub authentication failed: Invalid or expired token")
        elif response.status_code == 403:
            raise Exception("GitHub API rate limit exceeded or insufficient permissions")
        elif response.status_code == 404:
            raise Exception(f"Repository '{owner}/{repo}' not found or you don't have access")
        else:
            error_msg = f"Failed to fetch branches for {owner}/{repo}: {response.status_code} - {response.text}"
            raise Exception(error_msg)

    @staticmethod
    def commit_workflow_file(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        branch: str,
        file_path: str,
        content: str,
        message: str
    ) -> Dict[str, Any]:
        """
        Commit a workflow YAML file to the repository's .github/workflows/ directory.
        If the file already exists, creates a new versioned file.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL (default: https://api.github.com)
            owner: Repository owner (username or organization)
            repo: Repository name
            branch: Target branch name
            file_path: File path within repo (e.g., .github/workflows/deploy-service-prod.yml)
            content: YAML file content
            message: Commit message

        Returns:
            Dict with:
            - commit_sha: SHA of the commit
            - file_path: Final path where file was committed
            - commit_url: URL to view the commit
            - html_url: URL to view the file

        Raises:
            Exception: If API call fails
        """
        # Prepare headers
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        # Check if file exists and find available filename
        final_file_path = GitHubIntegration._find_available_filename(
            token, base_url, owner, repo, branch, file_path, headers
        )

        # Encode content to base64
        content_encoded = base64.b64encode(content.encode('utf-8')).decode('utf-8')

        # Prepare request body
        url = f"{base_url}/repos/{owner}/{repo}/contents/{final_file_path}"
        body = {
            "message": message,
            "content": content_encoded,
            "branch": branch
        }

        # Create file
        response = requests.put(url, headers=headers, json=body)

        if response.status_code in [200, 201]:
            result = response.json()
            commit_data = result.get("commit", {})
            content_data = result.get("content", {})

            return {
                "commit_sha": commit_data.get("sha"),
                "file_path": final_file_path,
                "commit_url": commit_data.get("html_url"),
                "html_url": content_data.get("html_url"),
                "success": True
            }
        elif response.status_code == 401:
            raise Exception("GitHub authentication failed: Invalid or expired token")
        elif response.status_code == 403:
            raise Exception("GitHub API rate limit exceeded or insufficient permissions")
        elif response.status_code == 404:
            raise Exception(f"Repository '{owner}/{repo}' or branch '{branch}' not found")
        elif response.status_code == 409:
            raise Exception(f"Conflict: File '{final_file_path}' already exists (SHA mismatch)")
        else:
            error_msg = f"Failed to commit file to {owner}/{repo}: {response.status_code} - {response.text}"
            raise Exception(error_msg)

    @staticmethod
    def update_or_create_file(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        branch: str,
        file_path: str,
        content: str,
        message: str
    ) -> Dict[str, Any]:
        """
        Update an existing file or create it if it doesn't exist.
        This method will overwrite the file if it exists.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL
            owner: Repository owner
            repo: Repository name
            branch: Target branch name
            file_path: File path within repo
            content: File content
            message: Commit message

        Returns:
            Dict with commit info

        Raises:
            Exception: If API call fails
        """
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        # Check if file exists to get its SHA
        sha = None
        check_url = f"{base_url}/repos/{owner}/{repo}/contents/{file_path}?ref={branch}"
        check_response = requests.get(check_url, headers=headers)

        if check_response.status_code == 200:
            # File exists, get SHA for update
            sha = check_response.json().get("sha")
            logger.info(f"File {file_path} exists, updating with SHA: {sha}")
        elif check_response.status_code == 404:
            # File doesn't exist, will create new
            logger.info(f"File {file_path} doesn't exist, creating new file")
        else:
            raise Exception(f"Failed to check file existence: {check_response.status_code} - {check_response.text}")

        # Encode content to base64
        content_encoded = base64.b64encode(content.encode('utf-8')).decode('utf-8')

        # Prepare request body
        url = f"{base_url}/repos/{owner}/{repo}/contents/{file_path}"
        body = {
            "message": message,
            "content": content_encoded,
            "branch": branch
        }

        # Add SHA if updating existing file
        if sha:
            body["sha"] = sha

        # Create or update file
        response = requests.put(url, headers=headers, json=body)

        if response.status_code in [200, 201]:
            result = response.json()
            commit_data = result.get("commit", {})
            content_data = result.get("content", {})

            return {
                "commit_sha": commit_data.get("sha"),
                "file_path": file_path,
                "commit_url": commit_data.get("html_url"),
                "html_url": content_data.get("html_url"),
                "success": True
            }
        else:
            error_msg = f"Failed to update/create file {file_path}: {response.status_code} - {response.text}"
            raise Exception(error_msg)

    @staticmethod
    def get_file_content(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        file_path: str,
        branch: str
    ) -> Optional[Dict[str, Any]]:
        """
        Fetch file content from GitHub repository.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL
            owner: Repository owner
            repo: Repository name
            file_path: File path within repo
            branch: Branch name

        Returns:
            Dict with file content and metadata, or None if file doesn't exist
            {
                "content": "decoded file content",
                "sha": "file sha",
                "encoding": "base64",
                "exists": True/False
            }

        Raises:
            Exception: If API call fails (except 404)
        """
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        url = f"{base_url}/repos/{owner}/{repo}/contents/{file_path}?ref={branch}"
        response = requests.get(url, headers=headers)

        if response.status_code == 200:
            data = response.json()
            # Decode base64 content
            content_encoded = data.get("content", "")
            content_decoded = base64.b64decode(content_encoded).decode('utf-8')

            logger.info(f"Successfully fetched file {file_path} from {branch}")
            return {
                "content": content_decoded,
                "sha": data.get("sha"),
                "encoding": data.get("encoding"),
                "exists": True
            }
        elif response.status_code == 404:
            # File doesn't exist
            logger.info(f"File {file_path} not found in branch {branch}")
            return {
                "content": None,
                "sha": None,
                "encoding": None,
                "exists": False
            }
        else:
            raise Exception(f"Failed to fetch file: {response.status_code} - {response.text}")

    @staticmethod
    def create_branch(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        branch_name: str,
        from_branch: str = "main"
    ) -> Dict[str, Any]:
        """
        Create a new branch from an existing branch.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL
            owner: Repository owner
            repo: Repository name
            branch_name: Name of the new branch to create
            from_branch: Source branch to create from (default: "main")

        Returns:
            Dict with branch information

        Raises:
            Exception: If API call fails
        """
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        # Get SHA of the source branch
        ref_url = f"{base_url}/repos/{owner}/{repo}/git/refs/heads/{from_branch}"
        ref_response = requests.get(ref_url, headers=headers)

        if ref_response.status_code != 200:
            raise Exception(f"Failed to get branch {from_branch}: {ref_response.status_code} - {ref_response.text}")

        ref_data = ref_response.json()
        sha = ref_data["object"]["sha"]

        # Create new branch from SHA
        create_ref_url = f"{base_url}/repos/{owner}/{repo}/git/refs"
        payload = {
            "ref": f"refs/heads/{branch_name}",
            "sha": sha
        }

        response = requests.post(create_ref_url, headers=headers, json=payload)

        if response.status_code == 201:
            result = response.json()
            logger.info(f"Successfully created branch {branch_name} from {from_branch}")
            return {
                "ref": result.get("ref"),
                "sha": result.get("object", {}).get("sha"),
                "success": True
            }
        elif response.status_code == 422:
            # Branch already exists
            logger.warning(f"Branch {branch_name} already exists")
            return {
                "ref": f"refs/heads/{branch_name}",
                "sha": sha,
                "success": True,
                "already_exists": True
            }
        else:
            raise Exception(f"Failed to create branch: {response.status_code} - {response.text}")

    @staticmethod
    def create_pull_request(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        head: str,
        base: str,
        title: str,
        body: str = None,
        draft: bool = False
    ) -> Dict[str, Any]:
        """
        Create a pull request from head branch to base branch.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL
            owner: Repository owner
            repo: Repository name
            head: Source branch where changes are
            base: Target branch to merge into (e.g., "main")
            title: Pull request title
            body: Pull request description (optional)
            draft: Create as draft PR (default: False)

        Returns:
            Dict with PR information

        Raises:
            Exception: If API call fails
        """
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        # Prepare pull request payload
        url = f"{base_url}/repos/{owner}/{repo}/pulls"
        payload = {
            "title": title,
            "head": head,
            "base": base,
            "draft": draft
        }

        # Add body if provided
        if body:
            payload["body"] = body

        logger.info(f"Creating pull request: {head} -> {base} in {owner}/{repo}")

        # Create pull request
        response = requests.post(url, headers=headers, json=payload)

        if response.status_code == 201:
            result = response.json()
            logger.info(f"Successfully created PR #{result.get('number')}: {result.get('html_url')}")

            return {
                "number": result.get("number"),
                "html_url": result.get("html_url"),
                "state": result.get("state"),
                "title": result.get("title"),
                "head": result.get("head", {}).get("ref"),
                "base": result.get("base", {}).get("ref"),
                "draft": result.get("draft"),
                "success": True
            }
        elif response.status_code == 422:
            # Handle validation errors (e.g., PR already exists)
            error_data = response.json()
            error_msg = error_data.get("message", "Validation failed")
            errors = error_data.get("errors", [])

            # Check if PR already exists
            if any("pull request already exists" in str(err).lower() for err in errors):
                logger.warning(f"Pull request already exists for {head} -> {base}")
                raise Exception(f"Pull request already exists for branch {head}")
            else:
                logger.error(f"Failed to create PR: {error_msg}, errors: {errors}")
                raise Exception(f"Failed to create pull request: {error_msg}")
        else:
            error_msg = f"Failed to create pull request: {response.status_code} - {response.text}"
            logger.error(error_msg)
            raise Exception(error_msg)

    @staticmethod
    def _find_available_filename(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        branch: str,
        file_path: str,
        headers: Dict[str, str],
        max_attempts: int = 10
    ) -> str:
        """
        Find an available filename by checking if file exists and incrementing version.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL
            owner: Repository owner
            repo: Repository name
            branch: Branch name
            file_path: Desired file path
            headers: Request headers
            max_attempts: Maximum versioning attempts

        Returns:
            Available file path (original or versioned)
        """
        # Try original filename first
        if not GitHubIntegration._file_exists(token, base_url, owner, repo, branch, file_path, headers):
            return file_path

        # File exists, try versioned filenames
        base_path = file_path.rsplit('.', 1)[0]  # Remove extension
        extension = file_path.rsplit('.', 1)[1] if '.' in file_path else ''

        for version in range(2, max_attempts + 2):
            versioned_path = f"{base_path}-v{version}.{extension}" if extension else f"{base_path}-v{version}"

            if not GitHubIntegration._file_exists(token, base_url, owner, repo, branch, versioned_path, headers):
                logger.info(f"Original file {file_path} exists, using versioned name: {versioned_path}")
                return versioned_path

        # If all versions exist, use timestamp-based name
        import time
        timestamp = int(time.time())
        timestamped_path = f"{base_path}-{timestamp}.{extension}" if extension else f"{base_path}-{timestamp}"
        logger.warning(f"All versions exist, using timestamp: {timestamped_path}")
        return timestamped_path

    @staticmethod
    def _file_exists(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        branch: str,
        file_path: str,
        headers: Dict[str, str]
    ) -> bool:
        """
        Check if a file exists in the repository.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL
            owner: Repository owner
            repo: Repository name
            branch: Branch name
            file_path: File path to check
            headers: Request headers

        Returns:
            True if file exists, False otherwise
        """
        url = f"{base_url}/repos/{owner}/{repo}/contents/{file_path}"
        params = {"ref": branch}

        try:
            response = requests.get(url, headers=headers, params=params)
            return response.status_code == 200
        except Exception as e:
            logger.debug(f"Error checking file existence: {e}")
            return False

    @staticmethod
    def create_empty_commit(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        branch: str,
        message: str
    ) -> Dict[str, Any]:
        """
        Create an empty commit to trigger a workflow.

        An empty commit has the same tree as its parent but with a new commit message.
        This is useful for triggering CI/CD workflows without making actual code changes.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL (default: https://api.github.com)
            owner: Repository owner (username or organization)
            repo: Repository name
            branch: Target branch name
            message: Commit message

        Returns:
            Dict with:
            - commit_sha: SHA of the new commit
            - commit_url: URL to view the commit
            - tree_sha: SHA of the tree (unchanged from parent)

        Raises:
            Exception: If API call fails
        """
        # Prepare headers
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        try:
            # Step 1: Get the current branch reference to find the latest commit
            ref_url = f"{base_url}/repos/{owner}/{repo}/git/refs/heads/{branch}"
            ref_response = requests.get(ref_url, headers=headers)

            if ref_response.status_code != 200:
                raise Exception(
                    f"Failed to get branch reference: {ref_response.status_code} - {ref_response.text}"
                )

            current_commit_sha = ref_response.json()["object"]["sha"]
            logger.info(f"Current commit SHA for branch '{branch}': {current_commit_sha}")

            # Step 2: Get the current commit details to find its tree
            commit_url = f"{base_url}/repos/{owner}/{repo}/git/commits/{current_commit_sha}"
            commit_response = requests.get(commit_url, headers=headers)

            if commit_response.status_code != 200:
                raise Exception(
                    f"Failed to get commit details: {commit_response.status_code} - {commit_response.text}"
                )

            tree_sha = commit_response.json()["tree"]["sha"]
            logger.info(f"Tree SHA: {tree_sha}")

            # Step 3: Create a new commit with the same tree (empty commit)
            create_commit_url = f"{base_url}/repos/{owner}/{repo}/git/commits"
            commit_data = {
                "message": message,
                "tree": tree_sha,
                "parents": [current_commit_sha]
            }

            create_response = requests.post(create_commit_url, headers=headers, json=commit_data)

            if create_response.status_code != 201:
                raise Exception(
                    f"Failed to create commit: {create_response.status_code} - {create_response.text}"
                )

            new_commit_sha = create_response.json()["sha"]
            commit_html_url = create_response.json()["html_url"]
            logger.info(f"Created new commit: {new_commit_sha}")

            # Step 4: Update the branch reference to point to the new commit
            update_ref_data = {
                "sha": new_commit_sha,
                "force": False  # Don't force push
            }

            update_response = requests.patch(ref_url, headers=headers, json=update_ref_data)

            if update_response.status_code != 200:
                raise Exception(
                    f"Failed to update branch reference: {update_response.status_code} - {update_response.text}"
                )

            logger.info(f"Updated branch '{branch}' to new commit {new_commit_sha}")

            return {
                "commit_sha": new_commit_sha,
                "commit_url": commit_html_url,
                "tree_sha": tree_sha,
                "success": True
            }

        except requests.exceptions.RequestException as e:
            logger.error(f"Network error creating empty commit: {str(e)}")
            raise Exception(f"Network error: {str(e)}")
        except KeyError as e:
            logger.error(f"Unexpected API response format: {str(e)}")
            raise Exception(f"Invalid API response: {str(e)}")
        except Exception as e:
            logger.error(f"Error creating empty commit: {str(e)}")
            raise

    @staticmethod
    def get_workflow_runs_by_commit(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        commit_sha: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get workflow runs triggered by a specific commit.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL (default: https://api.github.com)
            owner: Repository owner (username or organization)
            repo: Repository name
            commit_sha: Commit SHA to search for

        Returns:
            Dict with workflow run details if found, None otherwise:
            - run_id: GitHub Actions run ID
            - run_url: URL to view the workflow run
            - status: Workflow run status
            - conclusion: Workflow run conclusion

        Raises:
            Exception: If API call fails
        """
        # Prepare headers
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        try:
            # Get workflow runs for the specific commit
            url = f"{base_url}/repos/{owner}/{repo}/actions/runs"
            params = {
                "head_sha": commit_sha,
                "per_page": 1  # We only need the first run
            }

            response = requests.get(url, headers=headers, params=params)

            if response.status_code != 200:
                logger.warning(
                    f"Failed to get workflow runs: {response.status_code} - {response.text}"
                )
                return None

            data = response.json()
            workflow_runs = data.get("workflow_runs", [])

            if not workflow_runs:
                logger.info(f"No workflow runs found for commit {commit_sha}")
                return None

            # Get the first (most recent) workflow run
            run = workflow_runs[0]

            return {
                "run_id": str(run["id"]),
                "run_url": run["html_url"],
                "status": run["status"],
                "conclusion": run.get("conclusion"),
                "workflow_name": run["name"]
            }

        except requests.exceptions.RequestException as e:
            logger.error(f"Network error getting workflow runs: {str(e)}")
            return None
        except (KeyError, IndexError) as e:
            logger.error(f"Unexpected API response format: {str(e)}")
            return None
        except Exception as e:
            logger.error(f"Error getting workflow runs: {str(e)}")
            return None

    @staticmethod
    def commit_multiple_files(
        token: str,
        base_url: str,
        owner: str,
        repo: str,
        branch: str,
        files: List[Dict[str, str]],
        message: str
    ) -> Dict[str, Any]:
        """
        Commit multiple files in a single commit using Git Tree API.

        This method creates a single commit with multiple file changes, which prevents
        triggering workflows multiple times.

        Args:
            token: GitHub personal access token
            base_url: GitHub API base URL
            owner: Repository owner
            repo: Repository name
            branch: Target branch name
            files: List of dicts with 'path' and 'content' keys
                   Example: [{'path': '.github/workflows/deploy.yml', 'content': '...'}]
            message: Commit message

        Returns:
            Dict with:
            - commit_sha: SHA of the commit
            - commit_url: URL to view the commit
            - tree_sha: SHA of the tree
            - files_committed: List of file paths committed

        Raises:
            Exception: If API call fails
        """
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "RegObs-App",
            "X-GitHub-Api-Version": "2022-11-28"
        }

        try:
            # Step 1: Get the current branch reference
            ref_url = f"{base_url}/repos/{owner}/{repo}/git/refs/heads/{branch}"
            ref_response = requests.get(ref_url, headers=headers)

            if ref_response.status_code != 200:
                raise Exception(
                    f"Failed to get branch reference: {ref_response.status_code} - {ref_response.text}"
                )

            current_commit_sha = ref_response.json()["object"]["sha"]
            logger.info(f"Current commit SHA for branch '{branch}': {current_commit_sha}")

            # Step 2: Get the current commit to find its tree
            commit_url = f"{base_url}/repos/{owner}/{repo}/git/commits/{current_commit_sha}"
            commit_response = requests.get(commit_url, headers=headers)

            if commit_response.status_code != 200:
                raise Exception(
                    f"Failed to get commit details: {commit_response.status_code} - {commit_response.text}"
                )

            base_tree_sha = commit_response.json()["tree"]["sha"]
            logger.info(f"Base tree SHA: {base_tree_sha}")

            # Step 3: Create blobs for each file
            blobs = []
            for file in files:
                file_path = file['path']
                file_content = file['content']

                # Create blob for file content
                blob_url = f"{base_url}/repos/{owner}/{repo}/git/blobs"
                blob_data = {
                    "content": file_content,
                    "encoding": "utf-8"
                }

                blob_response = requests.post(blob_url, headers=headers, json=blob_data)

                if blob_response.status_code != 201:
                    raise Exception(
                        f"Failed to create blob for {file_path}: {blob_response.status_code} - {blob_response.text}"
                    )

                blob_sha = blob_response.json()["sha"]
                blobs.append({
                    "path": file_path,
                    "mode": "100644",  # Regular file
                    "type": "blob",
                    "sha": blob_sha
                })
                logger.info(f"Created blob for {file_path}: {blob_sha}")

            # Step 4: Create a new tree with all the blobs
            tree_url = f"{base_url}/repos/{owner}/{repo}/git/trees"
            tree_data = {
                "base_tree": base_tree_sha,
                "tree": blobs
            }

            tree_response = requests.post(tree_url, headers=headers, json=tree_data)

            if tree_response.status_code != 201:
                raise Exception(
                    f"Failed to create tree: {tree_response.status_code} - {tree_response.text}"
                )

            new_tree_sha = tree_response.json()["sha"]
            logger.info(f"Created new tree: {new_tree_sha}")

            # Step 5: Create a new commit with the new tree
            create_commit_url = f"{base_url}/repos/{owner}/{repo}/git/commits"
            commit_data = {
                "message": message,
                "tree": new_tree_sha,
                "parents": [current_commit_sha]
            }

            create_response = requests.post(create_commit_url, headers=headers, json=commit_data)

            if create_response.status_code != 201:
                raise Exception(
                    f"Failed to create commit: {create_response.status_code} - {create_response.text}"
                )

            new_commit_sha = create_response.json()["sha"]
            commit_html_url = create_response.json()["html_url"]
            logger.info(f"Created new commit: {new_commit_sha}")

            # Step 6: Update the branch reference to point to the new commit
            update_ref_data = {
                "sha": new_commit_sha,
                "force": False
            }

            update_response = requests.patch(ref_url, headers=headers, json=update_ref_data)

            if update_response.status_code != 200:
                raise Exception(
                    f"Failed to update branch reference: {update_response.status_code} - {update_response.text}"
                )

            logger.info(f"Updated branch '{branch}' to commit {new_commit_sha}")

            return {
                "commit_sha": new_commit_sha,
                "commit_url": commit_html_url,
                "tree_sha": new_tree_sha,
                "files_committed": [f["path"] for f in files],
                "success": True
            }

        except requests.exceptions.RequestException as e:
            logger.error(f"Network error committing multiple files: {str(e)}")
            raise Exception(f"Network error: {str(e)}")
        except KeyError as e:
            logger.error(f"Unexpected API response format: {str(e)}")
            raise Exception(f"Invalid API response: {str(e)}")
        except Exception as e:
            logger.error(f"Error committing multiple files: {str(e)}")
            raise
