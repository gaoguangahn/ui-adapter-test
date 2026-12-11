"""Export selected review conclusions and their screenshots in one workbook."""

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageOps
from xlsxwriter import Workbook


@dataclass(frozen=True)
class ExportRow:
    scene: str
    app: str
    page_path: str
    description: str
    screenshot: Path | None


def write_result_workbook(directory: Path, rows: list[ExportRow]) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    destination = directory / f"审核结果_{stamp}.xlsx"
    with TemporaryDirectory(prefix=".export-", dir=directory) as tmp:
        draft = Path(tmp) / destination.name
        with Workbook(draft, {"tmpdir": tmp}) as workbook:
            sheet = workbook.add_worksheet("审核结果")
            font = {"font_name": "Microsoft YaHei", "font_size": 10}
            header = workbook.add_format(font | {"bold": True, "bg_color": "#EAF0F5", "font_color": "#233B50",
                                                "valign": "vcenter", "bottom": 1, "bottom_color": "#C7D4DF"})
            body = workbook.add_format(font | {"text_wrap": True, "valign": "top", "bottom": 1,
                                              "bottom_color": "#E5E9EE"})
            sheet.hide_gridlines(2)
            sheet.freeze_panes(1, 0)
            sheet.set_row_pixels(0, 30)
            for column, (title, width) in enumerate(zip(
                    ("场景", "APP 名", "应用内路径", "问题描述", "图片"), (156, 156, 286, 384, 328))):
                sheet.set_column_pixels(column, column, width)
                sheet.write_string(0, column, title, header)

            for index, row in enumerate(rows, 1):
                for column, value in enumerate((row.scene, row.app, row.page_path, row.description)):
                    sheet.write_string(index, column, value, body)
                text_lines = sum(max(1, ceil(len(line) / 27)) for line in row.description.splitlines())
                image_height = write_screenshot(sheet, index, row.screenshot, body)
                sheet.set_row_pixels(index, max(68, image_height, min(510, 16 * text_lines + 16)))
            sheet.autofilter(0, 0, len(rows), 4)
        draft.rename(destination)
    return destination


def write_screenshot(sheet, index, path, cell_format):
    if path is not None:
        try:
            with Image.open(path) as source:
                picture = ImageOps.exif_transpose(source).convert("RGB")
            scale = min(1, 312 / picture.width, 384 / picture.height)
            data = BytesIO()
            picture.save(data, format="JPEG", quality=90)
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
        else:
            sheet.write_blank(index, 4, None, cell_format)
            sheet.insert_image(index, 4, "screenshot.jpg", {
                "image_data": data, "x_scale": scale, "y_scale": scale, "x_offset": 8, "y_offset": 8,
                "object_position": 1, "description": path.name,
            })
            return ceil(picture.height * scale) + 16
    sheet.write_string(index, 4, "截图缺失或无法读取", cell_format)
    return 0
