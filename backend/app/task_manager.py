"""任务队列：单 worker 串行推理 + SSE 进度广播。"""

import datetime
import queue
import threading
import time
import traceback
import uuid
from typing import Any, Callable, Dict, Optional

from .schemas import TaskDetail, TaskProgress
from utils import paths, categories


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


class TaskCancelled(Exception):
    """任务被取消（运行中收到取消请求时在进度检查点抛出）。"""


class TaskInfo:
    """单个任务的可变状态（线程间共享，GIL 保证字段更新原子性）。"""

    def __init__(self, task_id: str, task_type: str, payload: dict):
        self.id = task_id
        self.type = task_type
        self.payload = payload
        self.status = "queued"
        self.progress = TaskProgress()
        self.message = "排队中…"
        self.outputs: list[str] = []
        self.elapsed_seconds: Optional[float] = None
        self.steps_per_second: Optional[float] = None
        self.model_load_seconds: Optional[float] = None
        self.error: Optional[str] = None
        self.created_at = _now()
        self.finished_at: Optional[str] = None
        self.version = 0  # SSE 轮询用：每次变更自增
        self.cancel_requested = False  # 运行中取消：进度检查点置位后抛 TaskCancelled
        self.deleted = False  # 已删除：_loop 完成分支跳过落库/收编
        self.logs: list[str] = []
        self.attempts = 1  # 已执行次数（失败重试时自增，按配置上限重试）  # 运行日志（CLI 子进程 stdout/stderr 逐行回灌）

    def bump(self):
        self.version += 1

    def add_log(self, text: str, level: str = "info") -> None:
        """追加一条运行日志。

        空文本跳过；单行超长截断；总条数封顶，避免长任务撑爆内存与落库体积。
        level: info | warn | error（错误行在前端日志中高亮）。
        """
        if text is None:
            return
        line = str(text).strip()
        if not line:
            return
        line = line[:2000]
        tag = {"warn": "WARN", "error": "ERROR", "info": "INFO"}.get(level, "INFO")
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.logs.append(f"[{ts}] [{tag}] {line}")
        if len(self.logs) > 2000:
            del self.logs[: len(self.logs) - 2000]

    def set_progress(
        self,
        step: int,
        total: int,
        phase: str,
        percent: Optional[int] = None,
        preview_url: Optional[str] = None,
    ):
        # 取消检查点：所有 service 统一走 set_progress 上报进度，此处一处生效（docs/41 §1）
        if self.cancel_requested:
            raise TaskCancelled(f"任务 {self.id} 已取消")
        if percent is None:
            percent = int(round(step / total * 100)) if total else 0
        # 预览路径语义：None 保留已有预览（采样进度行回调不带预览，不能把预览线程刚
        # 写入的中途图覆盖掉）；"" 显式清空；非空字符串覆盖为新预览。
        if preview_url is None:
            preview_url = self.progress.preview_url
        elif preview_url == "":
            preview_url = None
        self.progress = TaskProgress(
            step=step,
            total=total,
            percent=min(100, max(0, percent)),
            phase=phase,
            preview_url=preview_url,
        )
        self.message = phase
        self.bump()

    def clear_preview(self) -> None:
        """主动清除中途预览图（任务开始 / 进入终态时调用）。"""
        self.progress.preview_url = None
        self.bump()

    def to_detail(self) -> TaskDetail:
        return TaskDetail(
            id=self.id,
            type=self.type,
            status=self.status,
            progress=self.progress,
            message=self.message,
            model=self.payload.get("model"),
            prompt=self.payload.get("prompt"),
            params=dict(self.payload),
            outputs=self.outputs,
            elapsed_seconds=self.elapsed_seconds,
            steps_per_second=self.steps_per_second,
            model_load_seconds=self.model_load_seconds,
            error=self.error,
            logs=list(self.logs),
            created_at=self.created_at,
            finished_at=self.finished_at,
        )


class TaskManager:
    """单一执行队列：提交 -> 排队 -> 串行执行 -> 完成/失败。

    所有任务进入同一个 FIFO 队列，单 worker 严格按提交先后串行执行，全局不并发。
    任务终态（succeeded/failed/cancelled）通过 moofile 落库（db_store），
    启动时从 db 恢复历史；残留的 queued/running 标记为 interrupted。
    """

    def __init__(self, executor: Callable[[TaskInfo], Any]):
        self._executor = executor
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._tasks: Dict[str, TaskInfo] = {}
        self._history: Dict[str, TaskInfo] = {}
        self._lock = threading.Lock()
        self._restore_history()
        self._migrate_works()
        # 单 worker 串行执行：各分组队列汇入同一执行流，全局串行、队列间不并发
        self._worker = threading.Thread(target=self._loop, name="task-worker", daemon=True)
        self._worker.start()
        # 进度落库线程：运行中任务每 2s 写一次进度到 db（docs/16 §1，前端刷新后轮询可恢复）
        self._flusher = threading.Thread(target=self._progress_flusher, name="task-flusher", daemon=True)
        self._flusher.start()

    def _progress_flusher(self) -> None:
        """节流持久化 running/queued 任务的实时进度。"""
        while True:
            time.sleep(2)
            try:
                with self._lock:
                    active = [t for t in self._tasks.values() if t.status in ("queued", "running")]
                for t in active:
                    try:
                        self._persist_task(t)
                    except Exception:  # noqa: BLE001
                        pass
            except Exception:  # noqa: BLE001
                pass

    # ---------------- 持久化 ----------------
    def _restore_history(self) -> None:
        """启动时从 moofile 恢复历史任务（docs/09 §5）。"""
        try:
            from .db_store import get_store

            rows = get_store().load_tasks(limit=500)
        except Exception:  # noqa: BLE001
            rows = []
        restored = 0
        for row in rows:
            tid = row.get("id", "")
            if not tid or tid in self._history:
                continue
            task = TaskInfo(tid, row.get("type", "unknown"), row.get("params") or {})
            raw_status = row.get("status", "interrupted")
            # 启动清理：上次服务残留的 queued/running 一律标记 interrupted（"服务重启中断"），
            # 并同步落库永久清空，避免前端 activeCount 卡死"开始"按钮
            if raw_status in ("queued", "running"):
                raw_status = "interrupted"
                try:
                    from .db_store import get_store

                    get_store().save_task({**row, "status": "interrupted", "finished_at": _now()})
                except Exception:  # noqa: BLE001
                    pass
            task.status = raw_status
            task.message = {"succeeded": "完成", "failed": "失败", "cancelled": "已取消"}.get(
                task.status, "服务重启中断"
            )
            pr = row.get("progress")
            if isinstance(pr, dict):
                task.progress = TaskProgress(
                    step=int(pr.get("step", 0) or 0),
                    total=int(pr.get("total", 1) or 1),
                    percent=int(pr.get("percent", 0) or 0),
                    phase=str(pr.get("phase", "") or ""),
                )
            task.outputs = list(row.get("outputs") or [])
            task.elapsed_seconds = row.get("elapsed_seconds")
            task.steps_per_second = row.get("steps_per_second")
            task.model_load_seconds = row.get("model_load_seconds")
            task.error = row.get("error")
            task.logs = list(row.get("logs") or [])
            task.created_at = row.get("created_at") or _now()
            task.finished_at = row.get("finished_at")
            # payload 补全 prompt/model 以便详情展示
            task.payload = {
                "prompt": row.get("prompt", ""),
                "model": row.get("model", ""),
                **task.payload,
            }
            self._history[tid] = task
            restored += 1
        if restored:
            print(f"[task-manager] restored {restored} history task(s) from db")

    def _persist_task(self, task: "TaskInfo") -> None:
        """任务落库（docs/09 §3.1 + docs/16 §1：含实时进度）；成功任务顺带写推理统计（§3.2）。"""
        try:
            from .db_store import get_store

            store = get_store()
            store.save_task(
                {
                    "id": task.id,
                    "type": task.type,
                    "status": task.status,
                    "model": task.payload.get("model", ""),
                    "prompt": str(task.payload.get("prompt", ""))[:2000],
                    "params": task.payload,
                    "progress": {
                        "step": task.progress.step,
                        "total": task.progress.total,
                        "percent": task.progress.percent,
                        "phase": task.progress.phase,
                    },
                    "outputs": task.outputs,
                    "elapsed_seconds": task.elapsed_seconds,
                    "steps_per_second": task.steps_per_second,
                    "model_load_seconds": task.model_load_seconds,
                    "error": task.error,
                    "logs": list(task.logs),
                    "created_at": task.created_at,
                    "finished_at": task.finished_at,
                }
            )
            if task.status == "succeeded" and task.elapsed_seconds is not None:
                store.save_stat(
                    {
                        "id": store.stats_util.generate_id("stat"),
                        "model": task.payload.get("model", ""),
                        "elapsed_seconds": task.elapsed_seconds,
                        "steps_per_second": task.steps_per_second,
                        "model_load_seconds": task.model_load_seconds,
                        "created_at": _now(),
                    }
                )
        except Exception as exc:  # noqa: BLE001
            print(f"[task-manager] persist task {task.id} failed: {exc}")

    def _migrate_works(self) -> None:
        """启动时把 outputs/ 历史批次收编进 db 作品库（docs/12 §7b）。"""
        try:
            from .works_store import get_works_store

            get_works_store().migrate_legacy()
        except Exception as exc:  # noqa: BLE001
            print(f"[works] migrate_legacy failed: {exc}")

    # 图像类任务：收编时由 decide 模型按提示词自动分类；视频/音频沿用各自分类
    _IMAGE_TYPES = {"text-to-image", "edit", "outpaint", "upscale"}
    _VIDEO_TYPES = {"text-to-video", "image-to-video", "video-motion"}

    def _resolve_category(self, task: "TaskInfo") -> str:
        """为收编作品确定分类：图像/视频任务优先 decide 模型判断，失败回退原分类/默认。"""
        payload = task.payload or {}
        existing = payload.get("category")
        decide_types = self._IMAGE_TYPES | self._VIDEO_TYPES
        if task.type not in decide_types:
            return existing if categories.is_valid(existing) else categories.default_category()
        prompt = str(payload.get("prompt", "")).strip()
        if prompt:
            try:
                from .services import decide_service

                result = decide_service.classify(prompt)
                return result["key"]
            except Exception as exc:  # noqa: BLE001 —— 分类失败不阻断收编
                print(f"[works] decide 分类失败，回退默认分类: {exc}")
        return existing if categories.is_valid(existing) else categories.default_category()

    def _ingest_works(self, task: "TaskInfo") -> None:
        """任务成功后：产物收编进 db 作品库（图片复制到 db/images + works 记录）。"""
        import re

        try:
            from .works_store import get_works_store

            stamp_re = re.compile(r"(\d{8}_\d{6})")
            stamp = ""
            images: list[str] = []
            for p in task.outputs:
                s = str(p).replace("\\", "/")
                m = stamp_re.search(s)
                if m:
                    stamp = m.group(1)
                images.append(s.rstrip("/").rsplit("/", 1)[-1])
            if not stamp or not images:
                return
            params = {
                **dict(task.payload),
                "elapsed_seconds": task.elapsed_seconds,
                "steps_per_second": task.steps_per_second,
                "model_load_seconds": task.model_load_seconds,
                "category": self._resolve_category(task),
            }
            get_works_store().ingest_batch(
                stamp=stamp,
                images=images,
                prompt=str(task.payload.get("prompt", ""))[:2000],
                params=params,
                type_=task.type,
                model=str(task.payload.get("model", "")),
                # 新生成默认不加入主页（收编但不 pin；主页 = pinned_only），质量合格由用户手动收录
                pinned=False,
                task_id=task.id,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[works] ingest task {task.id} failed: {exc}")

    # ---------------- 公开接口 ----------------
    def pre_register(self, task_type: str) -> TaskInfo:
        """预注册任务（占位 ID，用于上传文件落盘目录），submit 时覆盖同 ID。"""
        task_id = f"task_{uuid.uuid4().hex[:16]}"
        task = TaskInfo(task_id, task_type, {})
        with self._lock:
            self._tasks[task_id] = task
        return task

    def drop(self, task_id: str) -> None:
        """删除未入队的占位任务（上传失败时清理）。"""
        with self._lock:
            self._tasks.pop(task_id, None)

    def submit(self, task_type: str, payload: dict, task_id: Optional[str] = None) -> TaskInfo:
        if task_id is None:
            task_id = f"task_{uuid.uuid4().hex[:16]}"
        task = TaskInfo(task_id, task_type, payload)
        with self._lock:
            self._tasks[task_id] = task
        self._queue.put(task_id)
        return task

    def get(self, task_id: str) -> Optional[TaskInfo]:
        with self._lock:
            return self._tasks.get(task_id) or self._history.get(task_id)

    def list_recent(self, limit: int = 20) -> list[TaskInfo]:
        with self._lock:
            # 活动任务 + 历史任务（含 db 恢复的）合并，按创建时间倒序
            tasks = list(self._tasks.values()) + list(self._history.values())
            tasks.sort(key=lambda t: t.created_at, reverse=True)
            return tasks[:limit]

    def cancel(self, task_id: str) -> bool:
        task = self.get(task_id)
        if task is None or task.status not in ("queued", "running"):
            return False
        if task.status == "queued":
            # 排队中：直接置终态，worker 出队时跳过
            task.status = "cancelled"
            task.message = "已取消"
            task.finished_at = _now()
            task.bump()
            return True
        # 运行中：置取消标志，下一个进度检查点抛 TaskCancelled 中断（docs/41 §1）
        task.cancel_requested = True
        task.message = "取消中…"
        task.bump()
        return True

    def delete(self, task_id: str) -> bool:
        """删除任务记录：活动任务先取消（打断），终态任务直接移除；同步落库删除。"""
        task = self.get(task_id)
        if task is None:
            return False
        if task.status in ("queued", "running"):
            self.cancel(task_id)
        task.deleted = True
        with self._lock:
            self._tasks.pop(task_id, None)
            self._history.pop(task_id, None)
        try:
            from .db_store import get_store

            get_store().delete_task(task_id)
        except Exception:  # noqa: BLE001
            pass
        return True

    # ---------------- worker 执行 ----------------
    def _loop(self):
        # 单线程串行：单一 FIFO 队列，严格按提交先后出队，处理完再取下一个；全局不并发
        while True:
            task_id = self._queue.get()
            self._run_task(task_id)

    def _run_task(self, task_id: str):
        task = self.get(task_id)
        if task is None:
            return
        if task.status == "cancelled" or task.deleted:
            if not task.deleted:
                self._persist_task(task)
            return
        task.status = "running"
        task.set_progress(0, 1, "loading model", preview_url="")
        task.bump()
        try:
            outputs = self._executor(task)
            task.outputs = [str(p) for p in outputs]
            task.status = "succeeded"
            task.message = "完成"
            self._ingest_works(task)
        except TaskCancelled:
            task.status = "cancelled"
            task.message = "已取消"
        except Exception as exc:  # noqa: BLE001
            max_retries = paths.task_retry_max(task.type)
            if max_retries > 0 and task.attempts <= max_retries:
                task.attempts += 1
                task.add_log(
                    f"执行失败，第 {task.attempts - 1} 次重试（最多额外重试 {max_retries} 次）",
                    "warn",
                )
                task.status = "queued"
                task.error = None
                task.clear_preview()
                task.finished_at = None
                self._queue.put(task_id)
                return
            task.status = "failed"
            task.message = "失败"
            task.error = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()
            tb_lines = traceback.format_exc().strip().splitlines()
            for line in tb_lines[-25:]:
                task.add_log(line, "error")
        task.clear_preview()
        task.finished_at = _now()
        task.bump()
        if task.deleted:
            return
        self._persist_task(task)
        with self._lock:
            self._history[task_id] = task
            self._tasks.pop(task_id, None)
