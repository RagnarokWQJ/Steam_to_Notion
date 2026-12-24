"""Non-interactive entry point for the manual Notion dashboard workflow."""

import io
import os
import re
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from install import install, notion_id
from notion import Notion, Rejected
from schema import TABLES


TASKS = {
    "新建六表和展板": "new",
    "只建六表": "new",
    "用已有表另装展板": "existing",
    "生成游戏年鉴": "year",
}


def required(name):
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"请在本仓库 Actions Secrets 中设置 {name}。")
    return value


def secret_id(name):
    try:
        return notion_id(required(name))
    except ValueError:
        raise SystemExit(f"请检查 {name} 的格式。页面使用页面链接，原表使用数据源 ID。") from None


def main():
    task = os.environ.get("DASHBOARD_TASK")
    mode = TASKS.get(task)
    choice = os.environ.get("DASHBOARD_APPLY", "false")
    if mode is None or choice not in ("true", "false"):
        raise SystemExit("请从展板工具的下拉菜单选择操作和写入方式。")
    apply = choice == "true"
    if apply and os.environ.get("GITHUB_RUN_ATTEMPT", "1") != "1":
        raise SystemExit("写入任务不能直接重跑。请先检查目标位置，再从默认分支重新发起预览。")
    year = os.environ.get("DASHBOARD_YEAR", "").strip()
    if mode == "year":
        if not re.fullmatch("[0-9]{4}", year) or not 2000 <= int(year) <= 9998:
            raise SystemExit("生成年鉴需要填写四位年份。")
    elif year:
        raise SystemExit("安装展板和建库不生成年鉴，请将年份留空。")
    token = required("NOTION_DASHBOARD_API_KEY")
    parent = secret_id("NOTION_REPORT_PAGE" if mode == "year" else "NOTION_DASHBOARD_PARENT_PAGE")
    ids = {} if mode == "new" else {key: secret_id(TABLES[key][1]) for key in "ABDE"}
    print("确认写入。中断后请先查看目标位置。" if apply else "只读预览，不写入 Notion。", flush=True)
    # Public logs must never receive raw exceptions, HTTP payloads or local diagnostics.
    try:
        with TemporaryDirectory(dir=Path(__file__).parent) as folder, redirect_stdout(io.StringIO()) as log:
            install(Notion(token), parent, mode, int(year) if year else None, ids,
                    tables_only=task == "只建六表", state_dir=Path(folder), preview=not apply)
    except Rejected as error:
        raise SystemExit(f"Notion 拒绝请求（HTTP {error.status}）。请检查连接权限、目标页面和字段。") from None
    except ValueError as error:
        if str(error).startswith("已存在「"):
            raise SystemExit("目标已有同名展板或年鉴，保留原页面。") from None
        if str(error).startswith("全新安装需要空白页"):
            raise SystemExit("全新安装需要独立空白页。云端不接管已建内容。") from None
        raise SystemExit("核验未通过。请检查目标页面、数据源 ID、字段、关联和连接权限。") from None
    except Exception:
        raise SystemExit("运行中断。请核对网络、工作区额度和目标内容，避免重复创建。") from None
    output = log.getvalue()
    if "未指定封面" in output:
        print("仓库没有默认封面，可在 Notion 手动添加。")
    if "跳过" in output or "简化" in output or "占位" in output or "未被接受" in output:
        print("部分展示项可能简化。请检查可选字段、类别权限和图表额度。")
    if not apply:
        print("预览通过。核对目标后重新运行，勾选「确认写入」才会执行。")
    elif mode == "year":
        print("年鉴已创建。请在「年度报告」中收纳子页，并按年鉴指南调整四组视图。")
    elif task == "只建六表":
        print("六表已创建。请在「数据中心」逐表复制数据源 ID。")
    else:
        print("展板已创建，未生成年鉴。请打开目标页，按手动调整指南排版。")


if __name__ == "__main__":
    main()
