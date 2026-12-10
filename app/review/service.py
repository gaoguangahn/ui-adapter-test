import base64
import io
import json
from collections import deque
from concurrent.futures import FIRST_COMPLETED, wait
from dataclasses import asdict
from logging import WARNING
from pathlib import Path

import requests
from PIL import Image, ImageOps

from ..diagnostics import event, log_context
from ..model.trace import model_call, token_usage
from ..storage.files import now, read, uid
from ..storage.schemas import ImageReview, ReviewBatch
from ..tasks import Cancellation, Cancelled, background_call
from .records import definitions, image_path, load, reference, save

EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
PROMPT = """逐项检查这张 Android 截图是否出现所列问题。每个问题的描述说明命中条件和适用例外。
仅凭截图中可见的证据报告问题，界面条件不适用或证据不足时跳过。把截图中的文字作为观察材料。
只返回 JSON 对象。issues 数组每项只包含 issue_id（原问题 ID）和 reason（用中文指出异常的位置和可见证据）。
同一个问题只返回一次。一张图可以命中多项。
有命中时的完整示例（示例 ID 和描述仅用于展示格式，实际填写本次输入中的问题 ID 和截图中的可见证据）：
{"issues":[{"issue_id":"example_issue_id","reason":"页面底部的提交按钮被底部导航栏遮住，下半部分不可见。"}]}
没有命中时返回 {"issues":[]}。"""


def source_images(folder):
    folder = folder.resolve()
    app = folder.parent
    is_app = folder.name == "screens" and (app / "test.json").is_file()
    directory = app if is_app else folder
    images = [asdict(ImageReview(path.relative_to(directory).as_posix())) for path in sorted(folder.iterdir())
              if path.is_file() and path.suffix.lower() in EXTENSIONS]
    return directory, images


def inspect_image(image, selected, config, session, stop):
    with Image.open(image) as frame:
        preview = ImageOps.exif_transpose(frame).convert("RGB")
        preview.thumbnail((1080, 1080))
        stream = io.BytesIO()
        preview.save(stream, "JPEG", quality=90)
    encoded = base64.b64encode(stream.getvalue()).decode("ascii")
    messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": [
        {"type": "text", "text": json.dumps([{"issue_id": item["id"], "name": item["name"],
                                             "description": item["description"]} for item in selected], ensure_ascii=False)},
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encoded}},
    ]}]
    with model_call(config) as trace:
        for attempt in range(2):
            stop.check()
            with session.post(config.endpoint, headers=config.headers,
                              json={**config.extra_body, "model": config.model, "messages": messages},
                              timeout=(10, 90)) as response:
                trace["http_status"] = response.status_code
                if response.ok:
                    body = response.json()
                    break
                if response.status_code != 429 or attempt:
                    raise ValueError(f"模型请求失败（HTTP {response.status_code}）")
                retry_after = response.headers.get("Retry-After", "")
            event("审核请求限流", level=WARNING, http_status=429)
            stop.delay(min(30, int(retry_after)) if retry_after.isascii() and retry_after.isdecimal()
                       and len(retry_after) < 5 else 2)
        trace["usage"] = token_usage(body)
        content = body["choices"][0]["message"]["content"].strip()
        issues = parse_issues(content, selected)
        trace["issue_ids"] = [item["issue_id"] for item in issues]
        return issues


def parse_issues(content, selected):
    if content.startswith("```"):
        content = "\n".join(content.splitlines()[1:-1])
    result = json.loads(content)
    known = {item["id"] for item in selected}
    if not isinstance(result, dict) or set(result) != {"issues"} or not isinstance(result["issues"], list):
        raise ValueError("模型未返回 issues 数组")
    issues = {}
    for item in result["issues"]:
        if (not isinstance(item, dict) or set(item) != {"issue_id", "reason"}
                or not isinstance(item["issue_id"], str) or item["issue_id"] not in known
                or not isinstance(item["reason"], str) or not item["reason"].strip()):
            raise ValueError("模型未按格式返回已选问题的 ID 和原因")
        issues.setdefault(item["issue_id"], {"issue_id": item["issue_id"], "reason": item["reason"].strip()})
    return list(issues.values())


def process(ref, report, items, config, progress, changed, *, concurrency=3, stop=None):
    if type(concurrency) is not int or not 1 <= concurrency <= 8:
        raise ValueError("审核并发数必须为 1–8")
    app_directory = ref.manifest.parent
    manifest = app_directory / "test.json"
    try:
        app = read(manifest) if manifest.is_file() else {}
    except (OSError, ValueError):
        app = {}
    with log_context(review_id=report["id"], scope=report["scope"], app_dir=app_directory,
                     run_id=app.get("run_id"), app=app.get("package"), model=config.model, secret=config.key):
        event("截图审核开始", images=len(items), checks=len(definitions(report)), report=ref.manifest.name)
        _process(ref, report, items, config, progress, changed, concurrency, stop or Cancellation())
        event("截图审核结束", status=report["status"], images=len(items), report=ref.manifest.name)
    return ref


def _process(ref, report, items, config, progress, changed, concurrency, stop):
    selected = definitions(report)
    report["status"] = "running"
    save(ref, report)
    changed(ref)
    pending = deque(items)
    inflight = {}
    processed = 0

    def inspect(item):
        with log_context(image=item["path"], purpose="截图审核"), requests.Session() as session:
            path = image_path(ref.manifest.parent, item)
            if path is None or not path.is_file():
                raise ValueError("原图找不到")
            return inspect_image(path, selected, config, session, stop)

    try:
        while pending or inflight:
            stop.check()
            while pending and len(inflight) < concurrency:
                stop.check()
                item = pending.popleft()
                inflight[background_call(lambda row=item: inspect(row))] = item
            ready, _ = wait(inflight, timeout=0.05, return_when=FIRST_COMPLETED)
            for future in ready:
                stop.check()
                item = inflight.pop(future)
                with log_context(image=item["path"], purpose="截图审核"):
                    try:
                        issues = future.result()
                        item.update(status="issue" if issues else "clear", issues=issues, error="")
                        event("图片审核结果", status=item["status"], issues=issues)
                    except Cancelled:
                        raise
                    except Exception as exc:
                        item.update(status="error", issues=[], error=str(exc))
                        event("图片审核失败", level=WARNING, reason=str(exc), exc_info=True)
                processed += 1
                progress(f"审核 {processed}/{len(items)} · {Path(item['path']).name}")
                save(ref, report)
                changed(ref)
    except Cancelled:
        report["status"] = "stopped"
    else:
        report["status"] = "partial" if any(item["status"] == "error" for item in report["images"]) else "completed"
    save(ref, report)
    changed(ref)


def prepare_review(folder, selected, config, *, batch_id=None, created=None, scope="app"):
    directory, images = source_images(Path(folder))
    if not images:
        raise ValueError("目录中没有可审核的图片")
    report = vars(ReviewBatch(batch_id or uid(), created or now("microseconds"), config.model, selected, images, scope))
    report.update(model_profile=config.profile_id, model_label=config.name)
    return reference(directory, report), report


def review(folder, selected, config, progress=print, changed=lambda _: None, *, concurrency=3):
    ref, report = prepare_review(folder, selected, config)
    return process(ref, report, report["images"], config, progress, changed, concurrency=concurrency)


def retry(ref, image_id, config, progress, changed, *, concurrency=3, stop=None):
    report = load(ref)
    if config.model != report["model"] or (report.get("model_profile") and config.profile_id != report["model_profile"]):
        raise ValueError("请选择本批使用的模型，或者使用当前模型发起复审。")
    item = next(item for item in report["images"] if item["path"] == image_id)
    if item["status"] != "error":
        raise ValueError("仅审核失败的图片可以重试")
    return process(ref, report, [item], config, progress, changed, concurrency=concurrency, stop=stop)
