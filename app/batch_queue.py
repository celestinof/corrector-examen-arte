import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.gemini_pipeline import CorrectionOptions, ProviderConfig, run_correction_pipeline
from app.history_store import append_history_record
from app.pdf_splitter import split_pdf_auto_with_ai, split_pdf_fixed_pages
from app.rate_limiter import SlidingWindowRateLimiter
from app.schemas import CorreccionExamen


def _now_hhmmss() -> str:
    return datetime.now().strftime("%H:%M:%S")


@dataclass
class ExamJobItem:
    item_id: str
    filename: str
    pdf_bytes: bytes
    status: str = "pending"  # pending | processing | completed | error | cancelled
    stage: str = "queued"  # queued | ocr | analysis | grading | done | error | cancelled
    status_message: str = "En cola esperando turno..."
    logs: list[str] = field(default_factory=list)
    result: CorreccionExamen | None = None
    providers_used: dict[str, str] = field(default_factory=dict)
    error: str | None = None

    def add_log(self, msg: str) -> None:
        line = f"[{_now_hhmmss()}] {msg}"
        self.status_message = msg
        self.logs.append(line)
        if len(self.logs) > 25:
            self.logs = self.logs[-25:]

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "filename": self.filename,
            "status": self.status,
            "stage": self.stage,
            "status_message": self.status_message,
            "logs": self.logs,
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
    cancelled: bool = False
    splitting: bool = False
    split_done_pages: int = 0
    split_total_pages: int = 0
    split_message: str = ""
    split_error: str | None = None
    items: list[ExamJobItem] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        total = len(self.items)
        completed = sum(1 for item in self.items if item.status == "completed")
        errors = sum(1 for item in self.items if item.status == "error")
        cancelled_cnt = sum(1 for item in self.items if item.status == "cancelled")
        processing = sum(1 for item in self.items if item.status == "processing")
        pending = sum(1 for item in self.items if item.status == "pending")

        if self.cancelled and processing == 0 and not self.splitting:
            batch_status = "cancelled"
        elif self.splitting:
            batch_status = "splitting"
        elif self.split_error and total == 0:
            batch_status = "error"
        elif total > 0 and (completed + errors + cancelled_cnt) == total:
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
            "cancelled": self.cancelled,
            "splitting": self.splitting,
            "split_done_pages": self.split_done_pages,
            "split_total_pages": self.split_total_pages,
            "split_message": self.split_message,
            "split_error": self.split_error,
            "summary": {
                "total": total,
                "pending": pending,
                "processing": processing,
                "completed": completed,
                "errors": errors,
                "cancelled": cancelled_cnt,
            },
            "items": [item.to_dict() for item in self.items],
        }


class BatchQueueManager:
    """Gestiona la cola de lotes de exámenes respetando el límite RPM y permitiendo cancelación."""

    def __init__(self, rpm_limit: int = 15) -> None:
        self.rate_limiter = SlidingWindowRateLimiter(max_requests=rpm_limit, window_seconds=60.0)
        self._batches: dict[str, BatchJob] = {}
        self._queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self._worker_task: asyncio.Task[None] | None = None
        self._active_batch_id: str | None = None
        self._active_item_task: asyncio.Task[tuple[CorreccionExamen, dict[str, str]]] | None = None
        self._split_tasks: dict[str, asyncio.Task[None]] = {}

    def start(self) -> None:
        if self._worker_task is None or self._worker_task.done():
            self._worker_task = asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        for t in self._split_tasks.values():
            if not t.done():
                t.cancel()
        if self._active_item_task and not self._active_item_task.done():
            self._active_item_task.cancel()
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
        split_mode: str = "none",
        pages_per_student: int = 2,
    ) -> BatchJob:
        batch_id = uuid.uuid4().hex[:12]
        mode_clean = (split_mode or "none").strip().lower()

        if mode_clean in ("fixed", "auto"):
            batch = BatchJob(
                batch_id=batch_id,
                criterios_filename=criterios_filename,
                exam_model_names=exam_model_names,
                model=model,
                provider_config=provider_config,
                correction_options=correction_options or CorrectionOptions(),
                splitting=True,
                split_message="Iniciando separación de alumnos en PDF conjunto...",
                items=[],
            )
            self._batches[batch_id] = batch
            task = asyncio.create_task(
                self._split_and_enqueue(batch, examenes, mode_clean, pages_per_student)
            )
            self._split_tasks[batch_id] = task
            return batch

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

    async def _split_and_enqueue(
        self,
        batch: BatchJob,
        raw_pdfs: list[tuple[str, bytes]],
        split_mode: str,
        pages_per_student: int,
    ) -> None:
        try:
            all_split_items: list[tuple[str, bytes]] = []
            for fname, pdf_bytes in raw_pdfs:
                if batch.cancelled:
                    break
                if split_mode == "fixed":
                    batch.split_message = f"Dividiendo {fname} cada {pages_per_student} páginas..."
                    chunks = await asyncio.to_thread(
                        split_pdf_fixed_pages, fname, pdf_bytes, pages_per_student
                    )
                    all_split_items.extend(chunks)
                else:
                    async def on_prog(done: int, total: int, msg: str) -> None:
                        batch.split_done_pages = done
                        batch.split_total_pages = total
                        batch.split_message = msg

                    chunks = await split_pdf_auto_with_ai(
                        filename=fname,
                        pdf_bytes=pdf_bytes,
                        provider_config=batch.provider_config,
                        rate_limiter=self.rate_limiter,
                        on_progress=on_prog,
                    )
                    all_split_items.extend(chunks)

            if not batch.cancelled:
                for out_name, out_bytes in all_split_items:
                    item = ExamJobItem(
                        item_id=uuid.uuid4().hex[:10],
                        filename=out_name,
                        pdf_bytes=out_bytes,
                    )
                    batch.items.append(item)
                    self._queue.put_nowait((batch.batch_id, item.item_id))
                batch.split_message = f"Detectados {len(all_split_items)} exámenes. Corrigiendo..."
        except asyncio.CancelledError:
            batch.split_message = "División detenida por el usuario."
        except Exception as exc:
            batch.split_error = str(exc)
            batch.split_message = f"Error al dividir el PDF: {exc}"
        finally:
            batch.splitting = False
            self._split_tasks.pop(batch.batch_id, None)

    def get_batch(self, batch_id: str) -> BatchJob | None:
        return self._batches.get(batch_id)

    def cancel_batch(self, batch_id: str) -> BatchJob | None:
        batch = self._batches.get(batch_id)
        if not batch:
            return None
        batch.cancelled = True
        split_task = self._split_tasks.get(batch_id)
        if split_task and not split_task.done():
            split_task.cancel()
        for item in batch.items:
            if item.status == "pending":
                item.status = "cancelled"
                item.stage = "cancelled"
                item.add_log("Proceso detenido por el usuario antes de iniciarse.")
        if self._active_batch_id == batch_id and self._active_item_task and not self._active_item_task.done():
            self._active_item_task.cancel()
        return batch

    async def _worker_loop(self) -> None:
        while True:
            batch_id, item_id = await self._queue.get()
            try:
                batch = self._batches.get(batch_id)
                if not batch or batch.cancelled:
                    continue
                item = next((i for i in batch.items if i.item_id == item_id), None)
                if not item or item.status != "pending":
                    continue

                item.status = "processing"
                item.stage = "ocr"
                item.add_log("Iniciando corrección...")
                self._active_batch_id = batch_id

                async def update_stage(stage: str) -> None:
                    item.stage = stage

                async def add_log(msg: str) -> None:
                    item.add_log(msg)

                self._active_item_task = asyncio.create_task(
                    run_correction_pipeline(
                        provider_config=batch.provider_config,
                        correction_options=batch.correction_options,
                        examen_bytes=item.pdf_bytes,
                        examen_filename=item.filename,
                        rate_limiter=self.rate_limiter,
                        on_stage=update_stage,
                        on_log=add_log,
                    )
                )

                try:
                    result, providers_used = await self._active_item_task
                    item.result = result
                    item.providers_used = providers_used
                    item.status = "completed"
                    item.stage = "done"
                    append_history_record(
                        batch_id=batch.batch_id,
                        filename=item.filename,
                        exam_model_names=batch.exam_model_names,
                        criterios_filename=batch.criterios_filename,
                        model=batch.model,
                        providers_used=providers_used,
                        result=result.model_dump(),
                    )
                except asyncio.CancelledError:
                    item.status = "cancelled"
                    item.stage = "cancelled"
                    item.add_log("Corrección detenida por el usuario.")
                except Exception as exc:
                    item.status = "error"
                    item.stage = "error"
                    item.error = str(exc)
                    item.add_log(f"Error: {exc}")
                finally:
                    self._active_item_task = None
                    self._active_batch_id = None
            finally:
                self._queue.task_done()
