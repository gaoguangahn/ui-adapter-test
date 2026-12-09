# 适配测试

适配测试是一个 Windows 桌面工具。它通过 USB 操作 Android 真机，按自然语言目标遍历 App、保存截图，也可以用自定义问题定义审核测试截图或已有图片。

如果只使用现成的发布包，打开「适配测试.exe」旁的「使用说明.html」。源码中的说明见[使用说明](docs/使用说明.html)，数据格式和执行流程见[设计文档](DESIGN.md)。

## 项目结构

| 路径 | 职责 |
| --- | --- |
| `main.py`、`app/cli.py` | 图形界面入口和真机、审核调试命令。 |
| `app/ui/` | Python 界面控制器和结果视图状态。`app/ui/qml/` 包含 Qt Quick 页面、组件和应用图标。 |
| `app/devices/` | 发现 ADB 设备，按序列号建立 uiautomator2 连接，执行真机操作。 |
| `app/execution/` | 按场景、App、目标依次执行。`artifacts/` 负责截图归档和去重，`results.py` 读取测试结果。 |
| `app/exploration/` | 组织设备工具、控件观察和截图。`runtime/` 负责工具调用循环、上下文和进度摘要。 |
| `app/model/` | 模型配置、鉴权和 Chat Completions 客户端。 |
| `app/review/` | 逐图审核、校验模型返回、保存批次报告和重试。 |
| `app/storage/` | 配置和结果路径、场景和问题定义、数据类与本机凭据。 |
| `docs/使用说明.html` | 面向使用者的离线图文指南，打包时自动复制到 EXE 旁边。 |

执行链路为「选择场景和设备 → 每个目标由模型选择设备操作 → 应用结束后归档截图 → 按需审核」。测试结果页从设置里的保存位置读取批次。

## 模型、提示词和业务配置

| 想改的内容 | 修改位置 |
| --- | --- |
| 给当前用户添加或切换模型 | 「设置 → 添加模型」填写显示名称、实际模型 ID、Base URL 和 API Key，保存后在顶部选择。用户配置保存在 `config/models.json`，Key 存在 `config/model-credentials/`，由 Windows DPAPI 加密。 |
| 改全新安装的默认模型 | 修改 `app/model/profiles.py` 的 `DEFAULT`。已有的 `models.json` 会继续生效。 |
| 改鉴权、请求参数或接入协议 | `app/model/settings.py` 负责鉴权头和服务特定参数。`app/model/client.py` 负责探索请求，`app/review/service.py` 负责视觉审核请求。 |
| 改自动操作、摘要、截图时机 | `app/exploration/explore.py` 中的 `PROMPT`、`SUMMARY` 和探索预算。设备操作及操作后观察在 `device_tools.py`，运行循环在 `runtime/loop.py`。 |
| 改截图归档与去重 | `app/execution/artifacts/store.py` 处理模型标记和归档，`controls.py` 与 `dedup.py` 做控件和图像比较。 |
| 改业务目标或审核判据 | 在「执行测试」编辑场景和目标，在「问题定义」维护要检查的问题。默认场景在 `app/storage/plans.py`，默认问题在 `app/storage/issues.py`。 |
| 改审核提示词和输出格式 | `app/review/service.py` 的 `PROMPT` 和 `inspect_image()`。模型返回 `issues` 数组，条目包含 `issue_id` 和 `reason`。 |

模型接口使用 OpenAI 兼容的 Chat Completions。Base URL 可填写服务根地址或完整的 `/chat/completions` 地址。自动操作需要工具调用能力，截图审核需要图像输入。设置中的「测试连接」验证文本请求。探索、审核和测试连接统一发送 `thinking.type=disabled`，自定义网关需要接受这一参数。

## 从源码启动

在 Windows 上准备 uv 和 PowerShell 7。项目的 Python 版本范围、运行依赖和构建依赖均在 `pyproject.toml` 中声明。首次运行时从项目目录执行下列命令。已有 Python 3.12 的 `.venv` 时，可以跳过创建环境。

```powershell
uv venv --python 3.12
uv pip install --python .\.venv\Scripts\python.exe -r pyproject.toml --group build
.\.venv\Scripts\python.exe main.py
```

安装命令包含 `build` 组中的 PyInstaller。只运行源码时可省略 `--group build`。`uv pip install` 会从项目配置解析并安装依赖，无需锁文件。若使用 `uv sync --group build`，uv 会在本地生成 `uv.lock`，该文件已被 Git 忽略。

连接 Android 真机时，开启 USB 调试并在手机上确认电脑的授权。开发时也可从命令行调试。

```powershell
.\.venv\Scripts\python.exe main.py devices
.\.venv\Scripts\python.exe main.py run --serial 设备序列号 --package com.ss.android.ugc.aweme --name "外屏回归" --goal "浏览推荐信息流"
.\.venv\Scripts\python.exe main.py review 'D:\待审核图片' --issue "内容遮挡" --issue "文字裁切"
```

执行和审核可以用 `--model` 选择已保存的模型显示名称，用 `--ask-key` 临时输入 Key。命令行和界面共用当前运行目录的配置。

## 构建与发布

安装 `build` 组后，在项目目录运行 `.\build.ps1`。脚本用项目的虚拟环境调用 PyInstaller，以目录模式构建。中间产物在 `build/`，发布目录包含以下内容。

```text
dist/
└─ 适配测试/
   ├─ 适配测试.exe
   ├─ _internal/
   └─ 使用说明.html
```

交付时把这三个发布项放在同一个文件夹中。接收者可直接双击 EXE 或使用说明。现有安装目录中的 `config/` 和 `data/` 会在重新构建时保留。相同目录正在运行旧 EXE 时，先从界面退出再更新。

## 本地数据与 Git

源码运行时，`config/` 和默认的 `data/` 位于项目目录。运行 EXE 时，两者默认位于 EXE 同级。设置可以将结果放到其他可写的非 C 盘目录。

- `config/test-scenes/` 和 `config/issue-definitions/` 分别按文件保存测试场景和问题定义，可复制到另一台电脑同一位置。
- `config/models.json` 可以随配置迁移。换电脑或 Windows 用户后需要重新输入 Key。
- 测试批次保存到 `data/时间戳_名称/场景/App/`。`test.json` 记录执行，`screens/` 存有效截图，`invalid_screens/` 存排除的截图，`review_*.json` 按相对路径引用原图。
- Git 跟踪源码、构建脚本和文档。虚拟环境、运行配置、截图、发布包和旧数据备份均通过 `.gitignore` 排除。

## 停止测试和审核

执行中可点「停止测试」，已采集的截图照常归档。只有正常完成的 App 会自动送审。在「测试结果」勾选 App 后点「审核」可发起人工审核，执行中可停掉当前批次的审核。停止时已完成的审核结论会保留。关闭窗口时可选择「停止并退出」。

审核一图一请求，送审时最长边限制为 1080 px。设置中的「审核并发数」默认为 3，可调为 1–8。配置从下一次审核任务生效。

## 运行日志

EXE 同级的 `logs/日期/小时.log` 保存 UTF-8 日志，源码运行时则位于项目目录。每行一条记录，可以用文本编辑器搜索 `run_id`、`review_id`、应用包名或目标和步骤号。日志包括模型耗时、服务返回的 token 用量、工具调用、归档和逐图审核结果。日志只记录有限长度的返回摘要，截图和报告仍保存在任务结果目录下。日志目录由 Git 忽略。
