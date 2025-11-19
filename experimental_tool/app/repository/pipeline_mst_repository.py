"""
Pipeline Master Repository
Handles data access operations for pipeline_mst table
"""
from typing import Optional, Dict, Any
from sqlalchemy import select, and_, func, literal_column
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload
from app.db.models.pipeline_mst_model import PipelineMstModel
from app.db.models.pipeline_vendor_mst_model import PipelineVendorMstModel
from app.db.models.language_ref_model import LanguageRefModel
from app.db.models.pipeline_run_track_model import PipelineRunTrackModel
from app.repository.base_repository import BaseRepository


class PipelineMstRepository(BaseRepository[PipelineMstModel]):
    """Repository for PipelineMst operations"""

    def __init__(self, session: AsyncSession):
        super().__init__(PipelineMstModel, session)

    async def check_pipeline_exists(
        self,
        service_code: str,
        repo_url: str,
        branch: str,
        folder: Optional[str],
        language_code: str,
        environment: str
    ) -> Optional[PipelineMstModel]:
        """
        Check if a pipeline already exists for the given configuration.

        A pipeline is considered duplicate if it has the same:
        - service_code
        - repo_url
        - branch
        - folder (nullable match)
        - language_code
        - environment

        Args:
            service_code: Service code from services_mst
            repo_url: GitHub repository URL
            branch: Git branch name
            folder: Optional folder path within repo
            language_code: Language reference code
            environment: Deployment environment

        Returns:
            Existing pipeline if found, None otherwise
        """
        # Build the where clause conditions
        conditions = [
            self.model.service_mst_code == service_code,
            self.model.repo_url == repo_url,
            self.model.repo_branch == branch,
            self.model.language_ref_code == language_code,
            self.model.environment == environment,
        ]

        # Handle folder: NULL matches NULL, value matches value
        if folder is None:
            conditions.append(self.model.folder.is_(None))
        else:
            conditions.append(self.model.folder == folder)

        stmt = select(self.model).where(and_(*conditions))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_code(self, code: str) -> Optional[PipelineMstModel]:
        """
        Get pipeline by code.

        Args:
            code: Pipeline code

        Returns:
            Pipeline if found, None otherwise
        """
        return await self.get_by(code=code)

    async def get_all_by_service(
        self,
        service_code: str,
        skip: int = 0,
        limit: int = 100
    ) -> list[PipelineMstModel]:
        """
        Get all pipelines for a service with pagination.

        Args:
            service_code: Service code
            skip: Number of records to skip
            limit: Maximum number of records to return

        Returns:
            List of pipelines
        """
        filters = [self.model.service_mst_code == service_code]
        return await self.get_multi(skip=skip, limit=limit, filters=filters)

    async def get_pipelines_by_service(
        self,
        service_mst_code: str,
        skip: int = 0,
        limit: int = 100
    ) -> Dict[str, Any]:
        """
        Get all pipelines for a service with related data from joined tables.

        This method performs JOINs with:
        - pipeline_vendor_mst: to get pipeline_agent_enum
        - language_ref: to get language name
        - pipeline_run_track: to get last deploy time and status (LATERAL JOIN)

        Args:
            service_mst_code: Service code to filter pipelines
            skip: Number of records to skip for pagination
            limit: Maximum number of records to return

        Returns:
            Dict containing:
            - total: Total count of pipelines for the service
            - pipelines: List of pipeline dictionaries with all requested fields
        """
        # Create LATERAL subquery to get the most recent pipeline run
        latest_run_lateral = (
            select(
                PipelineRunTrackModel.created_at.label('last_deploy_time'),
                PipelineRunTrackModel.status.label('last_deploy_status')
            )
            .where(
                and_(
                    PipelineRunTrackModel.pipeline_mst_code == PipelineMstModel.code,
                    PipelineRunTrackModel.is_deleted == False
                )
            )
            .order_by(PipelineRunTrackModel.created_at.desc())
            .limit(1)
            .lateral('latest_run')
        )

        # Build the main query with JOINs
        stmt = (
            select(
                PipelineMstModel.environment,
                PipelineMstModel.created_at,
                PipelineMstModel.name,
                PipelineMstModel.code,
                PipelineMstModel.description,
                PipelineMstModel.repo_url,
                PipelineMstModel.repo_branch,
                PipelineMstModel.folder,
                PipelineVendorMstModel.pipeline_agent_enum,
                LanguageRefModel.name.label('language_name'),
                latest_run_lateral.c.last_deploy_time,
                latest_run_lateral.c.last_deploy_status
            )
            .select_from(PipelineMstModel)
            .join(
                PipelineVendorMstModel,
                PipelineMstModel.pipeline_vendor_mst_code == PipelineVendorMstModel.code
            )
            .join(
                LanguageRefModel,
                PipelineMstModel.language_ref_code == LanguageRefModel.code
            )
            .outerjoin(latest_run_lateral, literal_column('true'))  # LEFT JOIN LATERAL
            .where(
                and_(
                    PipelineMstModel.service_mst_code == service_mst_code,
                    PipelineMstModel.is_deleted == False
                )
            )
            .order_by(PipelineMstModel.created_at.desc())
        )

        # Get total count before pagination
        count_stmt = select(func.count()).select_from(
            select(PipelineMstModel.id)
            .select_from(PipelineMstModel)
            .where(
                and_(
                    PipelineMstModel.service_mst_code == service_mst_code,
                    PipelineMstModel.is_deleted == False
                )
            )
            .subquery()
        )
        total_result = await self.session.execute(count_stmt)
        total = total_result.scalar() or 0

        # Apply pagination
        stmt = stmt.offset(skip).limit(limit)

        # Execute query
        result = await self.session.execute(stmt)
        rows = result.all()

        # Transform results to dictionaries
        pipelines = []
        for row in rows:
            pipelines.append({
                "environment": row.environment.value if hasattr(row.environment, 'value') else row.environment,
                "created_at": row.created_at,
                "name": row.name,
                "code":row.code,
                "description": row.description,
                "repo_url": row.repo_url,
                "repo_branch": row.repo_branch,
                "folder": row.folder,
                "pipeline_agent": row.pipeline_agent_enum.value if hasattr(row.pipeline_agent_enum, 'value') else row.pipeline_agent_enum,
                "language": row.language_name,
                "last_deploy_time": row.last_deploy_time,
                "last_deploy_status": row.last_deploy_status.value if row.last_deploy_status and hasattr(row.last_deploy_status, 'value') else row.last_deploy_status
            })

        return {
            "total": total,
            "pipelines": pipelines
        }
