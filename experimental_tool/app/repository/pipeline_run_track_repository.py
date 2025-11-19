"""
Repository for PipelineRunTrack operations.
Handles database operations for pipeline run tracking.
"""

from typing import Optional, List
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models.pipeline_run_track_model import PipelineRunTrackModel
from app.core.enum import PipelineRunStatusEnum
import logging

logger = logging.getLogger(__name__)


class PipelineRunTrackRepository:
    """Repository for pipeline run track operations"""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(
        self,
        pipeline_mst_code: str,
        code: str,
        status: PipelineRunStatusEnum = PipelineRunStatusEnum.PENDING,
        log_url: Optional[str] = None,
        commit_sha: Optional[str] = None,
        github_run_id: Optional[str] = None,
        error_message: Optional[str] = None
    ) -> PipelineRunTrackModel:
        """
        Create a new pipeline run track record.

        Args:
            pipeline_mst_code: Code of the pipeline
            code: Unique code for this run
            status: Initial status (default: PENDING)
            log_url: URL to pipeline logs
            commit_sha: GitHub commit SHA
            github_run_id: GitHub Actions run ID
            error_message: Error message if any

        Returns:
            Created PipelineRunTrackModel instance
        """
        run_track = PipelineRunTrackModel(
            pipeline_mst_code=pipeline_mst_code,
            code=code,
            status=status,
            log_url=log_url,
            commit_sha=commit_sha,
            github_run_id=github_run_id,
            error_message=error_message,
            is_active=True,
            is_deleted=False
        )

        self.db.add(run_track)
        await self.db.commit()
        await self.db.refresh(run_track)

        logger.info(f"Created pipeline run track: {code}")
        return run_track

    async def get_by_code(self, code: str) -> Optional[PipelineRunTrackModel]:
        """
        Get pipeline run track by code.

        Args:
            code: Unique run code

        Returns:
            PipelineRunTrackModel or None
        """
        stmt = select(PipelineRunTrackModel).where(
            PipelineRunTrackModel.code == code,
            PipelineRunTrackModel.is_deleted == False
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_pipeline_code(
        self,
        pipeline_mst_code: str,
        limit: int = 10
    ) -> List[PipelineRunTrackModel]:
        """
        Get recent runs for a pipeline.

        Args:
            pipeline_mst_code: Pipeline code
            limit: Maximum number of runs to return

        Returns:
            List of PipelineRunTrackModel instances
        """
        stmt = (
            select(PipelineRunTrackModel)
            .where(
                PipelineRunTrackModel.pipeline_mst_code == pipeline_mst_code,
                PipelineRunTrackModel.is_deleted == False
            )
            .order_by(PipelineRunTrackModel.created_at.desc())
            .limit(limit)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def update(
        self,
        code: str,
        status: Optional[PipelineRunStatusEnum] = None,
        log_url: Optional[str] = None,
        commit_sha: Optional[str] = None,
        github_run_id: Optional[str] = None,
        error_message: Optional[str] = None
    ) -> Optional[PipelineRunTrackModel]:
        """
        Update pipeline run track record.

        Args:
            code: Unique run code
            status: Updated status
            log_url: Updated log URL
            commit_sha: Updated commit SHA
            github_run_id: Updated GitHub run ID
            error_message: Updated error message

        Returns:
            Updated PipelineRunTrackModel or None
        """
        # Build update dict with only provided values
        update_data = {}
        if status is not None:
            update_data["status"] = status
        if log_url is not None:
            update_data["log_url"] = log_url
        if commit_sha is not None:
            update_data["commit_sha"] = commit_sha
        if github_run_id is not None:
            update_data["github_run_id"] = github_run_id
        if error_message is not None:
            update_data["error_message"] = error_message

        if not update_data:
            logger.warning(f"No fields to update for run track: {code}")
            return await self.get_by_code(code)

        stmt = (
            update(PipelineRunTrackModel)
            .where(
                PipelineRunTrackModel.code == code,
                PipelineRunTrackModel.is_deleted == False
            )
            .values(**update_data)
            .returning(PipelineRunTrackModel)
        )

        result = await self.db.execute(stmt)
        await self.db.commit()

        updated_run = result.scalar_one_or_none()
        if updated_run:
            logger.info(f"Updated pipeline run track: {code}")

        return updated_run

    async def delete(self, code: str) -> bool:
        """
        Soft delete a pipeline run track record.

        Args:
            code: Unique run code

        Returns:
            True if deleted, False if not found
        """
        stmt = (
            update(PipelineRunTrackModel)
            .where(
                PipelineRunTrackModel.code == code,
                PipelineRunTrackModel.is_deleted == False
            )
            .values(is_deleted=True, is_active=False)
        )

        result = await self.db.execute(stmt)
        await self.db.commit()

        if result.rowcount > 0:
            logger.info(f"Deleted pipeline run track: {code}")
            return True
        return False

    async def get_run_history(
        self,
        pipeline_mst_code: Optional[str] = None,
        skip: int = 0,
        limit: int = 100
    ) -> dict:
        """
        Get pipeline run history with optional filtering by pipeline code.

        Args:
            pipeline_mst_code: Optional pipeline code to filter runs (None = all runs)
            skip: Number of records to skip for pagination
            limit: Maximum number of records to return

        Returns:
            Dict containing:
            - total: Total count of runs matching the filter
            - runs: List of PipelineRunTrackModel instances
        """
        from sqlalchemy import func, and_

        # Build base query with filters
        filters = [PipelineRunTrackModel.is_deleted == False]

        if pipeline_mst_code:
            filters.append(PipelineRunTrackModel.pipeline_mst_code == pipeline_mst_code)

        # Get total count
        count_stmt = select(func.count()).select_from(
            select(PipelineRunTrackModel.id)
            .select_from(PipelineRunTrackModel)
            .where(and_(*filters))
            .subquery()
        )
        total_result = await self.db.execute(count_stmt)
        total = total_result.scalar() or 0

        # Get paginated results
        stmt = (
            select(PipelineRunTrackModel)
            .where(and_(*filters))
            .order_by(PipelineRunTrackModel.created_at.desc())
            .offset(skip)
            .limit(limit)
        )

        result = await self.db.execute(stmt)
        runs = list(result.scalars().all())

        logger.info(f"Found {total} pipeline runs" + (f" for pipeline {pipeline_mst_code}" if pipeline_mst_code else ""))

        return {
            "total": total,
            "runs": runs
        }
