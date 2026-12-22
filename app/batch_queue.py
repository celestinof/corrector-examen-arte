import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.gemini_pipeline import CorrectionOptions, ProviderConfig, run_correction_pipeline
from app.rate_limiter import SlidingWindowRateLimiter
from app.schemas import CorreccionExamen


@dataclass
class ExamJobItem:
    item_id: str
    filename: str
    pdf_bytes: bytes
    status: str = "pending"  # pending | processing | completed | error
    stage: str = "queued"  # queued | ocr | analysis | grading | done | error
    result: CorreccionExamen | None = None
    providers_used: dict[str, str] = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "filename": self.filename,
            "status": self.status,
            "stage": self.stage,
            "result": self.result.model_dump() if self.result else None,
            "providers_used": self.providers_used,
            "error": self.error,
        }


@dataclass
class BatchJob:
    batch_id: str
    criterios_filename: str
    model: str
    provider_config: ProviderConfig
    exam_model_names: str = ""
    correction_options: CorrectionOptions = field(default_factory=CorrectionOptions)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    items: list[ExamJobItem] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        total = len(self.items)
        completed = sum(1 for item in self.items if item.status == "completed")
        errors = sum(1 for item in self.items if item.status == "error")
        processing = sum(1 for item in self.items if item.status == "processing")
        pending = sum(1 for item in self.items if item.status == "pending")

        if total > 0 and (completed + errors) == total:
            batch_status = "completed"
        elif processing > 0 or completed > 0 or errors > 0:
            batch_status = "processing"
        else:
            batch_status = "pending"

        return {
            "batch_id": self.batch_id,
            "criterios_filename": self.criterios_filename,
            "exam_model_names": self.exam_model_names,
            "model": self.model,
            "created_at": self.created_at,
            "status": batch_status,
            "summary": {
                "total": total,
                "pending": pending,
                "processing": processing,
                "completed": completed,
                "errors": errors,
            },
            "items": [item.to_dict() for item in self.items],
        }


class BatchQueueManager:
    """Gestiona la cola de lotes de exámenes respetando el límite RPM de Gemini."""

    def __init__(self, rpm_limit: int = 15) -> None:
        self.rate_limiter = SlidingWindowRateLimiter(max_requests=rpm_limit, window_seconds=60.0)
        self._batches: dict[str, BatchJob] = {}
        self._queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self._worker_task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        if self._worker_task and not self._worker_task.done():
            self._worker_task.cancel()
            try:
                await self._worker_task
            except asyncio.CancelledError:
                pass

    def create_batch(
        self,
        *,
        criterios_filename: str,
        exam_model_names: str = "",
        examenes: list[tuple[str, bytes]],
        model: str,
        provider_config: ProviderConfig,
        correction_options: CorrectionOptions | None = None,
    ) -> BatchJob:
        batch_id = uuid.uuid4().hex[:12]
        items = [
            ExamJobItem(
                item_id=uuid.uuid4().hex[:10],
                filename=filename,
                pdf_bytes=pdf_bytes,
            )
            for filename, pdf_bytes in examenes
        ]
        batch = BatchJob(
            batch_id=batch_id,
            criterios_filename=criterios_filename,
            exam_model_names=exam_model_names,
            model=model,
            provider_config=provider_config,
            correction_options=correction_options or CorrectionOptions(),
            items=items,
        )
        self._batches[batch_id] = batch
        for item in items:
            self._queue.put_nowait((batch_id, item.item_id))
        return batch

    def get_batch(self, batch_id: str) -> BatchJob | None:
        return self._batches.get(batch_id)

    async def _worker_loop(self) -> None:
        while True:
            batch_id, item_id = await self._queue.get()
            try:
                batch = self._batches.get(batch_id)
                if not batch:
                    continue
                item = next((i for i in batch.items if i.item_id == item_id), None)
                if not item:
                    continue

                item.status = "processing"
                item.stage = "ocr"

                async def update_stage(stage: str) -> None:
                    item.stage = stage

                try:
                    result, providers_used = await run_correction_pipeline(
                        provider_config=batch.provider_config,
                        correction_options=batch.correction_options,
                        examen_bytes=item.pdf_bytes,
                        examen_filename=item.filename,
                        rate_limiter=self.rate_limiter,
                        on_stage=update_stage,
                    )
                    item.result = result
                    item.providers_used = providers_used
                    item.status = "completed"
                    item.stage = "done"
                except Exception as exc:
                    item.status = "error"
                    item.stage = "error"
                    item.error = str(exc)
            finally:
                self._queue.task_done()
