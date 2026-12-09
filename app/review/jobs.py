from dataclasses import dataclass, field
from logging import WARNING

from ..diagnostics import event, log_context
from ..model.settings import ModelConfig
from ..tasks import Cancellation
from .records import ReviewRef, load, save
from .service import process, retry


@dataclass
class ReviewJob:
    run_key: str
    refs: list[ReviewRef]
    config: ModelConfig
    concurrency: int
    retry_image: str = ""
    stop: Cancellation = field(default_factory=Cancellation)

    def run(self, progress, changed):
        if self.retry_image:
            return retry(self.refs[0], self.retry_image, self.config, progress, changed,
                         concurrency=self.concurrency, stop=self.stop)
        failures = []
        for ref in self.refs:
            try:
                if self.stop.requested:
                    stop_queued(ref)
                    changed(ref)
                    continue
                def update(message):
                    progress(f"{ref.manifest.parent.name} · {message}")
                report = load(ref)
                process(ref, report, report["images"], self.config, update, changed,
                        concurrency=self.concurrency, stop=self.stop)
            except (OSError, ValueError) as error:
                with log_context(review_id=ref.batch_id, app_dir=ref.manifest.parent, secret=self.config.key):
                    event("审核任务失败", level=WARNING, reason=str(error), exc_info=True)
                failures.append(f"{ref.manifest.parent.name}：{error}")
        return failures


def stop_queued(ref):
    report = load(ref)
    if report["status"] == "pending":
        report["status"] = "stopped"
        save(ref, report)


def review_progress(report, *, live=False):
    if report is None:
        return {"state": "unreviewed", "status": "未审核", "percent": 0}
    images = report["images"]
    done = sum(item["status"] in ("clear", "issue", "error") for item in images)
    errors = sum(item["status"] == "error" for item in images)
    percent = (100 * done // len(images)) if images else 0
    state = report["status"]
    if state in ("pending", "running") and not live:
        state = "interrupted"
    statuses = {
        "pending": "排队中", "running": f"审核中 · {percent}%", "completed": "审核完成",
        "stopped": f"已停止 · {percent}%", "interrupted": f"上次审核中断 · {percent}%",
        "partial": f"部分失败 · {errors} 张",
    }
    return {"state": state, "status": statuses[state], "percent": percent}
