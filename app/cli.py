import argparse
import getpass
import json
import sys
from logging import WARNING
from pathlib import Path

from .diagnostics import configure_logs, event
from .model.profiles import ModelProfiles
from .storage.locations import Locations, prepare_results, program_directory


def main(argv=None):
    parser = argparse.ArgumentParser(description="适配测试工具")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("devices", help="列出 ADB 设备")
    run = commands.add_parser("run", help="运行一组真机目标")
    run.add_argument("--serial", required=True)
    run.add_argument("--package", required=True)
    run.add_argument("--goal", required=True, action="append")
    run.add_argument("--name", default="", help="测试名称，默认未命名")
    inspection = commands.add_parser("review", help="审核本地截图目录")
    inspection.add_argument("folder", type=Path)
    inspection.add_argument("--issue", action="append", required=True, help="问题名称或 ID，可重复指定")
    for action in (run, inspection):
        action.add_argument("--model", help="已保存的模型配置名称")
        action.add_argument("--ask-key", action="store_true", help="交互输入 Key")
    args = parser.parse_args(argv)
    configure_logs(program_directory() / "logs")
    event("程序启动", command=args.command or "desktop")
    if args.command is None:
        from .ui.quick import launch
        return launch()
    if args.command == "devices":
        from .devices.adb import discover
        print(json.dumps(discover(), ensure_ascii=False))
        return 0
    from .storage.files import uid
    from .storage.plans import KNOWN_APP_NAMES
    locations = Locations()
    try:
        profiles = ModelProfiles(locations.config_directory)
        profile = profiles.match(args.model) if args.model else (
            profiles.find(locations.settings["model"]) or profiles.match(""))
        key = getpass.getpass("API Key: ") if args.ask_key else None
        config = profiles.config(profile, key)
        if args.command == "run":
            from .execution.runner import execute
            results = prepare_results(locations.default_results)
            app = {"name": KNOWN_APP_NAMES.get(args.package, args.package), "package": args.package}
            scene = {"id": uid(), "name": "真机调试", "apps": [app], "goals": args.goal}
            outcome = execute(args.serial, [scene], config, results, name=args.name)
            if outcome.directory:
                print(outcome.directory)
            return 0 if outcome.status == "completed" else 1
        else:
            from .review.records import load
            from .review.service import review
            from .storage.issues import IssueStore
            definitions = IssueStore(locations.config_directory).load()
            selected = {}
            for name in args.issue:
                matches = [item for item in definitions if name in (item["id"], item["name"])]
                if len(matches) != 1:
                    raise ValueError(f"请提供可唯一匹配的问题名称或 ID：{name}")
                selected[matches[0]["id"]] = matches[0]
            ref = review(args.folder, list(selected.values()), config,
                         concurrency=locations.settings["review_concurrency"])
            print(ref.manifest)
            return 0 if load(ref)["status"] == "completed" else 1
    except (OSError, ValueError) as error:
        event("命令执行失败", level=WARNING, command=args.command, error_type=type(error).__name__)
        print(error, file=sys.stderr)
        return 1
