"""MOSS-Image SFT 中文设计排版能力批量测试（布局 JSON 提示词，横版 1920×1080）。

固定参数：
- 模型：moss-image-sft
- 分类：design
- 尺寸：1920×1080（横版）
- 提示词：MOSS-Image 可读的「布局 JSON」——summary.caption 描述整体风格/配色/版式，
  items 数组按 bbox 定位文字框（label=text）与装饰/图标框（label=element）。

坐标系：画布 1920×1080，中心为原点，x∈[-960,960]、y∈[-540,540]；
辅助函数 _box(l,t,r,b) 用 0~1 比例换算，避免手写越界/退化框。

成功产物默认收录主页（works pin + gallery pin）；日志落盘 batch_moss_layout_log.json，
失败不中断，可逐条续跑 / 重试。

用法（项目根目录，venv python）：
    .venv/Scripts/python.exe tools/batch_moss_layout_test.py check   # 仅校验 JSON/bbox，不提交
    .venv/Scripts/python.exe tools/batch_moss_layout_test.py run    # 串行提交 20 组
    .venv/Scripts/python.exe tools/batch_moss_layout_test.py retry  # 重跑失败条目
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.works_store import get_works_store  # noqa: E402
from backend.app.gallery_store import get_gallery_store  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
LOG_FILE = PROJECT_ROOT / "batch_moss_layout_log.json"

MODEL = "moss-image-sft"
CATEGORY = "design"
WIDTH, HEIGHT = 1920, 1080
CANVAS_W, CANVAS_H = 1920.0, 1080.0

STAMP_RE = re.compile(r"(\d{8}_\d{6})")


def _box(l: float, t: float, r: float, b: float) -> list[float]:
    """0~1 比例 → 横版中心原点坐标（x∈[-960,960]，y∈[-540,540]）。"""
    return [
        round(-CANVAS_W / 2 + l * CANVAS_W, 1),
        round(-CANVAS_H / 2 + t * CANVAS_H, 1),
        round(-CANVAS_W / 2 + r * CANVAS_W, 1),
        round(-CANVAS_H / 2 + b * CANVAS_H, 1),
    ]


def text_item(caption: str, text: str, bbox: list[float]) -> dict:
    return {"label": "text", "caption": caption, "text": text, "bbox": bbox}


def elem_item(caption: str, bbox: list[float]) -> dict:
    return {"label": "element", "caption": caption, "bbox": bbox}


# --------------------------------------------------------------------------- #
# 20 组设计排版主题（布局 JSON）。版式方向互不重复，覆盖标题层级、多栏卡片、
# 双栏菜单、网格表、左文右图、大字排印、包装/封面/海报等常见平面版式。
# --------------------------------------------------------------------------- #
LAYOUTS: list[dict] = [
    # 1. 促销活动海报：顶部大标题 + 三列卖点 + 底部口号
    {
        "summary": {"caption": "橙红渐变背景的节日促销海报，现代商业设计，顶部横贯大标题，中部三列圆角卖点卡片，底部通栏口号，高对比配色，字体层级分明"},
        "items": [
            text_item("粗体超大号白色主标题，横贯顶部，居中对齐", "年终大促 全场五折起", _box(0.06, 0.08, 0.94, 0.26)),
            text_item("副标题，浅色小字，居中", "限时三天 · 满 300 减 80 · 会员再享九折", _box(0.18, 0.28, 0.82, 0.38)),
            elem_item("圆角卖点卡片，浅白半透明底色", _box(0.06, 0.44, 0.32, 0.76)),
            elem_item("圆角卖点卡片，浅白半透明底色", _box(0.36, 0.44, 0.62, 0.76)),
            elem_item("圆角卖点卡片，浅白半透明底色", _box(0.66, 0.44, 0.92, 0.76)),
            text_item("卡片内标题，深色加粗", "爆款直降", _box(0.08, 0.48, 0.30, 0.58)),
            text_item("卡片内说明，深灰小字", "热销单品专区", _box(0.08, 0.60, 0.30, 0.72)),
            text_item("卡片内标题，深色加粗", "满额立减", _box(0.38, 0.48, 0.60, 0.58)),
            text_item("卡片内说明，深灰小字", "跨店叠加优惠", _box(0.38, 0.60, 0.60, 0.72)),
            text_item("卡片内标题，深色加粗", "会员专享", _box(0.68, 0.48, 0.90, 0.58)),
            text_item("卡片内说明，深灰小字", "积分双倍兑换", _box(0.68, 0.60, 0.90, 0.72)),
            text_item("底部通栏白色口号，加粗居中", "好物不等人，错过再等一年", _box(0.12, 0.82, 0.88, 0.93)),
        ],
    },
    # 2. 杂志封面：左侧刊名竖排大字 + 右侧导读列表
    {
        "summary": {"caption": "黑白极简杂志封面，米白纸张质感，左侧超大刊名，右侧纵向导读目录，细线分隔，编辑设计感强，留白克制"},
        "items": [
            text_item("刊名竖排，特大号黑色衬线粗体，占左侧", "设计月刊", _box(0.04, 0.10, 0.34, 0.90)),
            elem_item("细分隔线，纵向，黑白", _box(0.38, 0.12, 0.385, 0.88)),
            text_item("期号小字，右上", "2026 年 12 月 · 总第 128 期", _box(0.44, 0.10, 0.92, 0.18)),
            text_item("封面故事标题，黑色加粗", "重新理解城市与日常", _box(0.44, 0.26, 0.92, 0.38)),
            text_item("导读条目一，深灰", "01  字体排印的当代表达", _box(0.44, 0.46, 0.92, 0.54)),
            text_item("导读条目二，深灰", "02  网格系统与版面节奏", _box(0.44, 0.58, 0.92, 0.66)),
            text_item("导读条目三，深灰", "03  色彩在平面中的情绪", _box(0.44, 0.70, 0.92, 0.78)),
            elem_item("底部条形码元素", _box(0.44, 0.84, 0.70, 0.90)),
        ],
    },
    # 3. 科技品牌主视觉：顶部标语 + 三数据卡片 + 底部图标行
    {
        "summary": {"caption": "深蓝科技感主视觉，渐变背景与发光网格，顶部中英标语，中部三列数据卡片，底部线性图标，冷色调，未来感强"},
        "items": [
            text_item("顶部主标语，白色加粗，居中", "智能驱动 创想无界", _box(0.10, 0.10, 0.90, 0.26)),
            text_item("英文副标，浅蓝细体", "Infrastructure for the Next Generation", _box(0.16, 0.28, 0.84, 0.38)),
            elem_item("数据卡片，深蓝半透明圆角矩形", _box(0.08, 0.46, 0.32, 0.74)),
            elem_item("数据卡片，深蓝半透明圆角矩形", _box(0.36, 0.46, 0.62, 0.74)),
            elem_item("数据卡片，深蓝半透明圆角矩形", _box(0.66, 0.46, 0.92, 0.74)),
            text_item("大数字，高亮青色加粗", "99.9%", _box(0.10, 0.50, 0.30, 0.60)),
            text_item("说明小字，浅灰", "服务可用性", _box(0.10, 0.62, 0.30, 0.70)),
            text_item("大数字，高亮青色加粗", "10ms", _box(0.38, 0.50, 0.60, 0.60)),
            text_item("说明小字，浅灰", "端到端时延", _box(0.38, 0.62, 0.60, 0.70)),
            text_item("大数字，高亮青色加粗", "500+", _box(0.68, 0.50, 0.90, 0.60)),
            text_item("说明小字，浅灰", "接入企业", _box(0.68, 0.62, 0.90, 0.70)),
            elem_item("底部一排线性图标，青色发光", _box(0.20, 0.82, 0.80, 0.92)),
        ],
    },
    # 4. 新中式茶饮菜单：顶部品牌名 + 双栏品名价格
    {
        "summary": {"caption": "米白宣纸底色的新中式茶饮菜单，墨绿与暖棕点缀，顶部品牌名，下方左右双栏，左侧品名右侧价格，细线分割，东方雅致"},
        "items": [
            text_item("品牌名，墨绿书法体，居中顶部", "半山茶事", _box(0.30, 0.08, 0.70, 0.24)),
            text_item("英文小字，居中", "Fresh Tea · Seasonal Menu", _box(0.32, 0.26, 0.68, 0.34)),
            elem_item("分隔横线，墨绿细线", _box(0.12, 0.38, 0.88, 0.385)),
            text_item("品名，深色加粗，左栏", "桂花龙井拿铁", _box(0.10, 0.46, 0.40, 0.55)),
            text_item("价格，深棕加粗，左栏右侧", "¥ 22", _box(0.42, 0.46, 0.48, 0.55)),
            text_item("品名，深色加粗，左栏", "茉莉白桃冷萃", _box(0.10, 0.60, 0.40, 0.69)),
            text_item("价格，深棕加粗", "¥ 20", _box(0.42, 0.60, 0.48, 0.69)),
            text_item("品名，深色加粗，右栏", "乌龙厚乳茶", _box(0.54, 0.46, 0.84, 0.55)),
            text_item("价格，深棕加粗，右栏右侧", "¥ 24", _box(0.86, 0.46, 0.92, 0.55)),
            text_item("品名，深色加粗，右栏", "陈皮洛神花", _box(0.54, 0.60, 0.84, 0.69)),
            text_item("价格，深棕加粗", "¥ 18", _box(0.86, 0.60, 0.92, 0.69)),
            text_item("底部备注小字，居中", "季节限定 · 鲜茶现萃 · 不加植脂末", _box(0.18, 0.82, 0.82, 0.90)),
        ],
    },
    # 5. 音乐会演出海报：居中标题 + 时间地点条 + 嘉宾曲目列表
    {
        "summary": {"caption": "深紫夜色背景的音乐会海报，舞台光束与音符元素，居中大标题，下方时间地点信息条，嘉宾与曲目纵向排列，氛围浪漫"},
        "items": [
            text_item("主标题，白色衬线粗体，居中", "城市月光室内音乐会", _box(0.12, 0.10, 0.88, 0.26)),
            text_item("副标题，浅紫细体", "弦乐四重奏 · 经典与新作", _box(0.22, 0.28, 0.78, 0.38)),
            elem_item("信息条，深紫半透明圆角矩形", _box(0.18, 0.44, 0.82, 0.56)),
            text_item("时间地点，白色居中", "12 月 28 日 19:30 ｜ 音乐厅三号厅", _box(0.20, 0.46, 0.80, 0.54)),
            text_item("曲目一，浅灰", "01  《月光》贝多芬", _box(0.20, 0.64, 0.80, 0.72)),
            text_item("曲目二，浅灰", "02  《弦乐小夜曲》莫扎特", _box(0.20, 0.76, 0.80, 0.84)),
            elem_item("底部装饰音符元素，淡紫色", _box(0.40, 0.88, 0.60, 0.94)),
        ],
    },
    # 6. 招聘宣传页：左侧岗位列表 + 右侧福利标签网格
    {
        "summary": {"caption": "清爽蓝白招聘宣传页，左侧岗位纵向列表，右侧福利标签圆角网格，底部行动按钮，商务简洁，层级清晰"},
        "items": [
            text_item("顶部主标题，深蓝加粗", "加入我们 一起做有温度的产品", _box(0.08, 0.08, 0.92, 0.22)),
            text_item("岗位一，深色加粗", "前端工程师", _box(0.08, 0.32, 0.42, 0.42)),
            text_item("岗位一要求，灰色小字", "熟悉 Vue 与工程化，三年以上经验", _box(0.08, 0.44, 0.42, 0.52)),
            text_item("岗位二，深色加粗", "AI 应用工程师", _box(0.08, 0.58, 0.42, 0.68)),
            text_item("岗位二要求，灰色小字", "多模态落地经验，熟悉模型推理", _box(0.08, 0.70, 0.42, 0.78)),
            elem_item("右侧福利标签，浅蓝圆角", _box(0.56, 0.32, 0.74, 0.44)),
            elem_item("右侧福利标签，浅蓝圆角", _box(0.78, 0.32, 0.94, 0.44)),
            elem_item("右侧福利标签，浅蓝圆角", _box(0.56, 0.52, 0.74, 0.64)),
            elem_item("右侧福利标签，浅蓝圆角", _box(0.78, 0.52, 0.94, 0.64)),
            text_item("标签文字，深蓝", "弹性工作", _box(0.57, 0.35, 0.73, 0.41)),
            text_item("标签文字，深蓝", "年度体检", _box(0.79, 0.35, 0.93, 0.41)),
            text_item("标签文字，深蓝", "学习补贴", _box(0.57, 0.55, 0.73, 0.61)),
            text_item("标签文字，深蓝", "团建出游", _box(0.79, 0.55, 0.93, 0.61)),
            elem_item("底部行动按钮，深蓝圆角矩形", _box(0.34, 0.82, 0.66, 0.93)),
            text_item("按钮文字，白色加粗居中", "投递简历", _box(0.36, 0.84, 0.64, 0.91)),
        ],
    },
    # 7. 产品发布 Banner：左标题特性 + 右配图占位
    {
        "summary": {"caption": "左右分栏的产品发布横幅，左文右图，深灰背景，左侧标题与特性列表，右侧产品渲染占位框，现代科技风，留白充足"},
        "items": [
            text_item("左侧主标题，白色特大号加粗", "新一代 AI 创作工作站", _box(0.06, 0.18, 0.50, 0.34)),
            text_item("左侧副标题，浅灰", "本地部署 · 隐私可控 · 一站式图文音视频", _box(0.06, 0.38, 0.50, 0.48)),
            text_item("特性一，浅灰", "✓  图像 / 视频 / 音频多模态", _box(0.06, 0.56, 0.50, 0.64)),
            text_item("特性二，浅灰", "✓  模型按需一键配置", _box(0.06, 0.68, 0.50, 0.76)),
            elem_item("右侧产品占位，深灰描边圆角矩形，带柔光", _box(0.58, 0.16, 0.94, 0.80)),
            elem_item("右下角装饰斜线元素", _box(0.58, 0.84, 0.94, 0.88)),
        ],
    },
    # 8. 书籍封面：居中书名 + 作者 + 腰封横条
    {
        "summary": {"caption": "暖白纸质书籍封面，深墨绿书脊感，居中书名大字，作者署名下方，中部一条腰封横条推荐语，竖版阅读节奏，文艺克制"},
        "items": [
            text_item("书名，特大号墨绿衬线粗体，居中", "版面之美", _box(0.20, 0.18, 0.80, 0.36)),
            text_item("副标题，深灰细体，居中", "平面设计中的秩序与留白", _box(0.24, 0.40, 0.76, 0.50)),
            elem_item("腰封横条，墨绿底色通栏", _box(0.10, 0.58, 0.90, 0.70)),
            text_item("腰封推荐语，白色居中", "写给每一位在意细节的设计者", _box(0.12, 0.60, 0.88, 0.68)),
            text_item("作者署名，深灰，居中", "著 / 陈序", _box(0.36, 0.78, 0.64, 0.86)),
            elem_item("底部出版社小字标识", _box(0.40, 0.90, 0.60, 0.94)),
        ],
    },
    # 9. 展览信息海报：顶部展名 + 导语 + 三栏参展方
    {
        "summary": {"caption": "浅色美术馆展览海报，黑白加一抹朱红，顶部展名，中部导语，下方三栏参展机构，网格排版，文档感强"},
        "items": [
            text_item("展名，黑色加粗特大号", "物候与城市 当代设计展", _box(0.08, 0.10, 0.92, 0.26)),
            text_item("导语，深灰小字，左对齐", "以日常物件为切口，观察设计如何回应季节、地理与生活节奏。", _box(0.08, 0.32, 0.62, 0.44)),
            elem_item("参展方栏一，细线圆角矩形", _box(0.08, 0.56, 0.32, 0.80)),
            elem_item("参展方栏二，细线圆角矩形", _box(0.36, 0.56, 0.62, 0.80)),
            elem_item("参展方栏三，细线圆角矩形", _box(0.66, 0.56, 0.92, 0.80)),
            text_item("机构一标题，深色加粗", "城市美术馆", _box(0.10, 0.60, 0.30, 0.68)),
            text_item("机构一说明，灰色小字", "策展与研究支持", _box(0.10, 0.70, 0.30, 0.76)),
            text_item("机构二标题，深色加粗", "独立设计室", _box(0.38, 0.60, 0.60, 0.68)),
            text_item("机构二说明，灰色小字", "展品创作团队", _box(0.38, 0.70, 0.60, 0.76)),
            text_item("机构三标题，深色加粗", "青年艺术家", _box(0.68, 0.60, 0.90, 0.68)),
            text_item("机构三说明，灰色小字", "参展作品作者", _box(0.68, 0.70, 0.90, 0.76)),
            text_item("底部展期信息，朱红小字", "展期：2026.12.20 — 2027.02.18", _box(0.08, 0.88, 0.60, 0.94)),
        ],
    },
    # 10. 健身课程表：周历网格
    {
        "summary": {"caption": "亮橙与深灰搭配的健身课程表，网格表格排版，表头为星期，格内课程名与时段，运动活力风，对齐严谨"},
        "items": [
            text_item("顶部标题，深灰加粗", "本周健身课程表", _box(0.08, 0.06, 0.92, 0.18)),
            elem_item("表头行，橙色底色通栏", _box(0.06, 0.24, 0.94, 0.34)),
            text_item("表头文字，白色加粗：周一", "周一", _box(0.06, 0.26, 0.24, 0.32)),
            text_item("表头文字，白色加粗：周三", "周三", _box(0.24, 0.26, 0.42, 0.32)),
            text_item("表头文字，白色加粗：周五", "周五", _box(0.42, 0.26, 0.60, 0.32)),
            text_item("表头文字，白色加粗：周日", "周日", _box(0.60, 0.26, 0.94, 0.32)),
            elem_item("课程网格，深灰细线格子", _box(0.06, 0.34, 0.94, 0.86)),
            text_item("课程名，深色", "燃脂操 19:00", _box(0.08, 0.42, 0.22, 0.52)),
            text_item("课程名，深色", "力量训练 18:30", _box(0.26, 0.42, 0.40, 0.52)),
            text_item("课程名，深色", "瑜伽舒展 19:30", _box(0.44, 0.42, 0.58, 0.52)),
            text_item("课程名，深色", "普拉提 10:00", _box(0.62, 0.42, 0.92, 0.52)),
            text_item("课程名，深色", "搏击有氧 19:00", _box(0.08, 0.64, 0.22, 0.74)),
            text_item("课程名，深色", "核心训练 18:30", _box(0.26, 0.64, 0.40, 0.74)),
            text_item("课程名，深色", "拉伸放松 19:00", _box(0.44, 0.64, 0.58, 0.74)),
            text_item("课程名，深色", "户外慢跑 08:30", _box(0.62, 0.64, 0.92, 0.74)),
            text_item("底部备注，灰色小字", "穿运动鞋 · 自备水杯 · 课前 10 分钟签到", _box(0.08, 0.90, 0.80, 0.96)),
        ],
    },
    # 11. 旅行攻略：顶部标题 + 目的地卡片
    {
        "summary": {"caption": "清新青绿旅行攻略版式，顶部标题，下方目的地卡片纵向排列，每卡含地名与要点，轻盈自然，图文分区明确"},
        "items": [
            text_item("主标题，深绿加粗", "三天两夜 山间慢旅行攻略", _box(0.08, 0.08, 0.92, 0.22)),
            text_item("副标题，浅灰绿小字", "路线 · 住宿 · 美食 · 拍照机位一览", _box(0.08, 0.26, 0.60, 0.34)),
            elem_item("目的地卡片，浅绿半透明圆角", _box(0.06, 0.42, 0.94, 0.58)),
            elem_item("目的地卡片，浅绿半透明圆角", _box(0.06, 0.62, 0.94, 0.78)),
            text_item("地名，深色加粗", "Day 1  溪谷古村", _box(0.08, 0.45, 0.50, 0.53)),
            text_item("要点，灰色小字", "午后抵达，逛石板巷，尝土家腊肉", _box(0.08, 0.53, 0.90, 0.57)),
            text_item("地名，深色加粗", "Day 2  高山草甸", _box(0.08, 0.65, 0.50, 0.73)),
            text_item("要点，灰色小字", "清晨看云海，徒步环线，山顶野餐", _box(0.08, 0.73, 0.90, 0.77)),
            elem_item("底部装饰山形线条", _box(0.30, 0.86, 0.70, 0.92)),
        ],
    },
    # 12. 电商节日促销：活动名 + 价格标签 + 优惠模块
    {
        "summary": {"caption": "红金配色电商节日促销页，顶部活动名，中部大价格标签与优惠模块并排，底部通栏，热闹醒目，促销层级分明"},
        "items": [
            text_item("活动名，白色特大号加粗，金色描边", "双旦礼遇季", _box(0.16, 0.08, 0.84, 0.24)),
            text_item("副标题，金色小字", "好物清单 · 限时直降 · 礼袋赠完即止", _box(0.22, 0.26, 0.78, 0.34)),
            elem_item("价格标签，红色圆角矩形", _box(0.08, 0.44, 0.44, 0.74)),
            elem_item("优惠模块，深红半透明圆角", _box(0.52, 0.44, 0.92, 0.74)),
            text_item("价格，金色特大号加粗", "¥ 199 起", _box(0.10, 0.50, 0.42, 0.62)),
            text_item("商品名，白色小字", "精选礼盒套装", _box(0.10, 0.64, 0.42, 0.70)),
            text_item("优惠标题，白色加粗", "领券再减", _box(0.54, 0.48, 0.90, 0.58)),
            text_item("优惠内容，浅金小字", "满 299 减 50，跨店可叠加", _box(0.54, 0.62, 0.90, 0.70)),
            text_item("底部口号，白色加粗居中", "年末囤好货，礼赠更体面", _box(0.16, 0.84, 0.84, 0.93)),
        ],
    },
    # 13. 品牌礼盒包装：居中品牌名 + 产品名 + 规格
    {
        "summary": {"caption": "雅致礼盒包装正面，米金底色配深棕烫金，居中品牌与产品名，下方规格信息，两侧装饰纹样，高端克制，对称排版"},
        "items": [
            elem_item("顶部装饰纹样，金色细线与叶片", _box(0.30, 0.10, 0.70, 0.20)),
            text_item("品牌名，深棕衬线粗体居中", "寻味集", _box(0.30, 0.28, 0.70, 0.42)),
            text_item("产品名，金色加粗居中", "四季糕点礼盒", _box(0.26, 0.48, 0.74, 0.60)),
            text_item("规格说明，深灰小字居中", "8 枚装 ｜ 手工烘焙 ｜ 净含量 480g", _box(0.24, 0.66, 0.76, 0.74)),
            elem_item("底部装饰纹样，金色细线对称", _box(0.30, 0.82, 0.70, 0.88)),
        ],
    },
    # 14. 周年庆主视觉：超大周年数字 + 主题 + 时间
    {
        "summary": {"caption": "深色周年庆主视觉，霓虹蓝紫渐变光晕，超大周年数字居中作主视觉，上方主题下方时间地点，视觉冲击强，节日氛围"},
        "items": [
            text_item("周年大数字，超大号发光加粗居中", "10 周年", _box(0.18, 0.20, 0.82, 0.52)),
            text_item("主题标语，白色加粗居中", "同行十载 共赴新程", _box(0.20, 0.58, 0.80, 0.70)),
            elem_item("信息条，深色半透明圆角", _box(0.30, 0.76, 0.70, 0.86)),
            text_item("时间地点，浅蓝居中", "2026.12.30  线上周年庆典", _box(0.32, 0.78, 0.68, 0.84)),
            elem_item("顶部装饰星点光斑", _box(0.10, 0.10, 0.90, 0.16)),
        ],
    },
    # 15. 教育培训宣传：课程名 + 大纲模块 + 讲师条
    {
        "summary": {"caption": "蓝白教育培训宣传页，顶部课程名，中部三列大纲模块，底部讲师与联系方式，规整网格，专业可信"},
        "items": [
            text_item("课程名，深蓝加粗", "AI 图像创作实战营", _box(0.08, 0.08, 0.92, 0.22)),
            text_item("副标题，灰色小字", "从提示词到本地部署，系统掌握多模态落地", _box(0.08, 0.26, 0.70, 0.34)),
            elem_item("大纲模块一，浅蓝圆角", _box(0.06, 0.42, 0.32, 0.72)),
            elem_item("大纲模块二，浅蓝圆角", _box(0.36, 0.42, 0.62, 0.72)),
            elem_item("大纲模块三，浅蓝圆角", _box(0.66, 0.42, 0.92, 0.72)),
            text_item("模块标题，深蓝加粗", "提示词工程", _box(0.08, 0.46, 0.30, 0.55)),
            text_item("模块要点，深灰小字", "构图 · 风格 · 版式描述", _box(0.08, 0.58, 0.30, 0.68)),
            text_item("模块标题，深蓝加粗", "模型部署", _box(0.38, 0.46, 0.60, 0.55)),
            text_item("模块要点，深灰小字", "本地推理与显存优化", _box(0.38, 0.58, 0.60, 0.68)),
            text_item("模块标题，深蓝加粗", "作品落地", _box(0.68, 0.46, 0.90, 0.55)),
            text_item("模块要点，深灰小字", "海报 · 品牌视觉 · 出图流程", _box(0.68, 0.58, 0.90, 0.68)),
            elem_item("底部讲师信息条，深蓝通栏", _box(0.06, 0.82, 0.94, 0.93)),
            text_item("讲师与联系方式，白色居中", "主讲：陈序 ｜ 扫码领取课程大纲", _box(0.10, 0.84, 0.90, 0.91)),
        ],
    },
    # 16. 美食菜单双栏：招牌菜 + 价格标签
    {
        "summary": {"caption": "暖棕美食菜单，牛皮纸质感，双栏排布招牌菜，左侧菜名与描述右侧价格标签，烟火气与食欲感，排版松弛有度"},
        "items": [
            text_item("店名，深棕书法体居中顶部", "巷口小馆", _box(0.32, 0.08, 0.68, 0.22)),
            elem_item("分隔横线，棕色细线", _box(0.14, 0.28, 0.86, 0.285)),
            text_item("菜名，深色加粗", "招牌红烧肉", _box(0.08, 0.38, 0.38, 0.47)),
            text_item("菜描述，灰色小字", "肥而不腻，配米饭一绝", _box(0.08, 0.49, 0.38, 0.56)),
            text_item("价格标签，棕色圆角，右侧", "¥ 38", _box(0.40, 0.40, 0.48, 0.47)),
            text_item("菜名，深色加粗", "酸辣土豆丝", _box(0.08, 0.62, 0.38, 0.71)),
            text_item("菜描述，灰色小字", "酸辣开胃，爽脆下饭", _box(0.08, 0.73, 0.38, 0.80)),
            text_item("价格标签，棕色圆角，右侧", "¥ 16", _box(0.40, 0.64, 0.48, 0.71)),
            text_item("菜名，深色加粗", "番茄炖牛腩", _box(0.56, 0.38, 0.86, 0.47)),
            text_item("菜描述，灰色小字", "汤浓肉烂，暖身暖胃", _box(0.56, 0.49, 0.86, 0.56)),
            text_item("价格标签，棕色圆角", "¥ 42", _box(0.88, 0.40, 0.94, 0.47)),
            text_item("菜名，深色加粗", "清炒时蔬", _box(0.56, 0.62, 0.86, 0.71)),
            text_item("菜描述，灰色小字", "当日鲜蔬，清爽少油", _box(0.56, 0.73, 0.86, 0.80)),
            text_item("价格标签，棕色圆角", "¥ 18", _box(0.88, 0.64, 0.94, 0.71)),
            text_item("底部备注，深棕小字居中", "食材当日采购 · 现点现炒", _box(0.24, 0.88, 0.76, 0.94)),
        ],
    },
    # 17. 公益活动海报：居中标语 + 行动号召 + 数据点
    {
        "summary": {"caption": "米白与墨绿公益海报，克制温和，居中主题标语，下方行动号召与三项数据点，简洁有力，人文气息"},
        "items": [
            text_item("主标语，墨绿加粗居中", "给山野多留一片绿色", _box(0.16, 0.16, 0.84, 0.32)),
            text_item("副标语，深灰小字居中", "每一次低碳出行，都是对自然的回馈", _box(0.20, 0.36, 0.80, 0.46)),
            elem_item("数据点一，细线圆形", _box(0.14, 0.56, 0.32, 0.76)),
            elem_item("数据点二，细线圆形", _box(0.39, 0.56, 0.57, 0.76)),
            elem_item("数据点三，细线圆形", _box(0.64, 0.56, 0.82, 0.76)),
            text_item("数据大字，墨绿加粗", "12 万", _box(0.15, 0.60, 0.31, 0.68)),
            text_item("数据说明，灰色小字", "参与人次", _box(0.15, 0.70, 0.31, 0.74)),
            text_item("数据大字，墨绿加粗", "8 千棵", _box(0.40, 0.60, 0.56, 0.68)),
            text_item("数据说明，灰色小字", "已植树木", _box(0.40, 0.70, 0.56, 0.74)),
            text_item("数据大字，墨绿加粗", "36 城", _box(0.65, 0.60, 0.81, 0.68)),
            text_item("数据说明，灰色小字", "覆盖城市", _box(0.65, 0.70, 0.81, 0.74)),
            elem_item("底部行动按钮，墨绿圆角", _box(0.36, 0.84, 0.64, 0.94)),
            text_item("按钮文字，白色加粗居中", "立即报名", _box(0.38, 0.86, 0.62, 0.92)),
        ],
    },
    # 18. 数码产品参数页：型号标题 + 参数表 + 特性标签
    {
        "summary": {"caption": "深灰数码产品参数页，左侧型号标题，中部参数表行，右侧特性标签，工业风冷灰，信息密度高，对齐严谨"},
        "items": [
            text_item("型号标题，白色加粗", "Pro 无线降噪耳机", _box(0.06, 0.10, 0.50, 0.24)),
            text_item("型号副标题，浅灰小字", "空间音频 · 主动降噪 · 长续航", _box(0.06, 0.28, 0.50, 0.36)),
            elem_item("参数表行，深灰细线分隔", _box(0.06, 0.46, 0.52, 0.74)),
            text_item("参数名，浅灰", "续航时间", _box(0.08, 0.48, 0.26, 0.56)),
            text_item("参数值，白色加粗", "42 小时", _box(0.34, 0.48, 0.50, 0.56)),
            text_item("参数名，浅灰", "降噪深度", _box(0.08, 0.60, 0.26, 0.68)),
            text_item("参数值，白色加粗", "-48dB", _box(0.34, 0.60, 0.50, 0.68)),
            elem_item("特性标签一，灰蓝圆角", _box(0.60, 0.46, 0.76, 0.58)),
            elem_item("特性标签二，灰蓝圆角", _box(0.78, 0.46, 0.94, 0.58)),
            elem_item("特性标签三，灰蓝圆角", _box(0.60, 0.64, 0.76, 0.76)),
            text_item("标签文字，白色", "蓝牙 5.4", _box(0.61, 0.48, 0.75, 0.56)),
            text_item("标签文字，白色", "双设备连接", _box(0.79, 0.48, 0.93, 0.56)),
            text_item("标签文字，白色", "快充 10 分钟", _box(0.61, 0.66, 0.75, 0.74)),
            elem_item("底部产品轮廓线稿", _box(0.30, 0.82, 0.70, 0.92)),
        ],
    },
    # 19. 城市文化节海报：节名 + 板块网格 + 日期地点
    {
        "summary": {"caption": "明快多彩城市文化节海报，顶部节名，中部板块网格（音乐/市集/展览/工作坊），底部日期地点，年轻热闹，网格清晰"},
        "items": [
            text_item("节名，深色特大号加粗", "江岸城市文化节", _box(0.10, 0.08, 0.90, 0.24)),
            text_item("副标题，彩色小字", "音乐 · 市集 · 展览 · 工作坊 一站相聚", _box(0.14, 0.28, 0.86, 0.36)),
            elem_item("板块卡片一，彩色圆角", _box(0.06, 0.44, 0.30, 0.66)),
            elem_item("板块卡片二，彩色圆角", _box(0.35, 0.44, 0.59, 0.66)),
            elem_item("板块卡片三，彩色圆角", _box(0.64, 0.44, 0.92, 0.66)),
            text_item("板块名，白色加粗", "现场音乐", _box(0.08, 0.52, 0.28, 0.60)),
            text_item("板块名，白色加粗", "创意市集", _box(0.37, 0.52, 0.57, 0.60)),
            text_item("板块名，白色加粗", "公共艺术", _box(0.66, 0.52, 0.90, 0.60)),
            elem_item("板块卡片四，彩色圆角", _box(0.20, 0.72, 0.80, 0.84)),
            text_item("板块名，白色加粗", "手作工作坊", _box(0.22, 0.75, 0.78, 0.82)),
            text_item("底部日期地点，深色加粗", "12 月 31 日 ｜ 滨江文化广场", _box(0.16, 0.90, 0.84, 0.96)),
        ],
    },
    # 20. 极简字体排印海报：大字标题 + 副标题 + 留白几何
    {
        "summary": {"caption": "纯白极简字体排印海报，黑与单一几何色块，超大标题字占据画面，副标题与几何元素在留白中平衡，现代主义排版，无多余装饰"},
        "items": [
            elem_item("右上几何色块，纯黑矩形", _box(0.66, 0.10, 0.90, 0.34)),
            text_item("超大主标题，黑色粗体左对齐，分两行", "秩序\n与留白", _box(0.08, 0.20, 0.62, 0.62)),
            text_item("副标题，深灰细体左对齐", "Typography as Visual Rhythm", _box(0.08, 0.66, 0.60, 0.74)),
            elem_item("底部细线，黑色通栏", _box(0.08, 0.82, 0.90, 0.825)),
            text_item("角落编号小字，黑色", "No.20 / Layout Study", _box(0.08, 0.86, 0.40, 0.92)),
        ],
    },
]


# --------------------------------------------------------------------------- #
# HTTP / 任务轮询 / 主页收录 / 日志
# --------------------------------------------------------------------------- #
def http_post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def http_get(path: str) -> dict:
    with urllib.request.urlopen(BASE_URL + path, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def wait_task(task_id: str, timeout: int = 600) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(2)
        d = http_get(f"/api/tasks/{task_id}")
        st = d.get("status")
        if st in ("succeeded", "failed", "cancelled"):
            return {
                "status": st,
                "outputs": d.get("outputs") or [],
                "error": d.get("error"),
                "elapsed": d.get("elapsed_seconds"),
            }
    return {"status": "timeout", "outputs": [], "error": "轮询超时", "elapsed": None}


def pin_outputs(outputs: list[str], retries: int = 6, interval: float = 1.5) -> int:
    ws = get_works_store()
    gs = get_gallery_store()
    pinned = 0
    for out in outputs:
        s = str(out).replace("\\", "/")
        m = STAMP_RE.search(s)
        if not m:
            continue
        stamp = m.group(1)
        image = s.rsplit("/", 1)[-1]
        ok = False
        for _ in range(retries):
            if ws.set_pinned(stamp, image, True):
                gs.pin(stamp, image)
                ok = True
                break
            time.sleep(interval)
        if ok:
            pinned += 1
    return pinned


def rebuild_summary(items: list[dict]) -> dict:
    summary = {"total": len(items), "succeeded": 0, "failed": 0, "by_model": {}, "by_size": {}}
    for rec in items:
        if rec.get("status") == "succeeded":
            summary["succeeded"] += 1
        else:
            summary["failed"] += 1
        summary["by_model"][rec.get("model", "?")] = summary["by_model"].get(rec.get("model", "?"), 0) + 1
        size = f"{rec.get('width')}x{rec.get('height')}"
        summary["by_size"][size] = summary["by_size"].get(size, 0) + 1
    return summary


def save_log(items: list[dict]) -> None:
    LOG_FILE.write_text(
        json.dumps({"summary": rebuild_summary(items), "items": items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_items() -> list[dict]:
    if LOG_FILE.exists():
        return json.loads(LOG_FILE.read_text(encoding="utf-8")).get("items", [])
    return []


# --------------------------------------------------------------------------- #
# 校验
# --------------------------------------------------------------------------- #
def validate_layouts() -> list[str]:
    """校验布局 JSON 结构、bbox 边界与退化框；返回告警列表。"""
    warnings: list[str] = []
    x_min, x_max = -CANVAS_W / 2, CANVAS_W / 2
    y_min, y_max = -CANVAS_H / 2, CANVAS_H / 2
    for idx, layout in enumerate(LAYOUTS, 1):
        assert isinstance(layout, dict), f"#{idx} 不是对象"
        assert "summary" in layout and "items" in layout, f"#{idx} 缺 summary/items"
        text_boxes: list[tuple[str, list[float]]] = []
        for it in layout["items"]:
            assert it.get("label") in ("text", "element"), f"#{idx} item label 非法"
            b = it["bbox"]
            assert len(b) == 4, f"#{idx} bbox 长度非法"
            x1, y1, x2, y2 = b
            assert x1 < x2 and y1 < y2, f"#{idx} 退化框: {b}"
            assert x_min <= x1 and x2 <= x_max and y_min <= y1 and y2 <= y_max, f"#{idx} 越界: {b}"
            if it["label"] == "text":
                assert it.get("text"), f"#{idx} 文字框缺 text 内容"
                text_boxes.append((it["text"], b))
            # element 为卡片底色 / 装饰容器，允许被内嵌文字覆盖，不参与重叠比对
        # 文字-文字重叠仅告警（模型可容忍，版面问题交由出图评估）
        for i in range(len(text_boxes)):
            for j in range(i + 1, len(text_boxes)):
                (ta, a), (tb, c) = text_boxes[i], text_boxes[j]
                if a[0] < c[2] and c[0] < a[2] and a[1] < c[3] and c[1] < a[3]:
                    warnings.append(f"#{idx} 文字框重叠：《{ta}》×《{tb}》")
    return warnings


def _build_body(layout: dict) -> dict:
    return {
        "prompt": json.dumps(layout, ensure_ascii=False),
        "model": MODEL,
        "category": CATEGORY,
        "width": WIDTH,
        "height": HEIGHT,
    }


def run() -> None:
    items = load_items()
    done = {i for i, r in enumerate(items) if r.get("status") == "succeeded"}
    plan = [i for i in range(len(LAYOUTS)) if i not in done]
    total = len(plan)
    print(f"[run] 目标 {len(LAYOUTS)} 组，已成功 {len(done)}，待提交 {total} 组", flush=True)

    for n, li in enumerate(plan, 1):
        layout = LAYOUTS[li]
        body = _build_body(layout)
        rec = {
            "index": li + 1,
            "category": CATEGORY,
            "model": MODEL,
            "width": WIDTH,
            "height": HEIGHT,
            "summary": layout["summary"]["caption"],
            "prompt": body["prompt"],
        }
        print(f"[{n}/{total}] #{li + 1} {WIDTH}x{HEIGHT} {MODEL}", flush=True)
        try:
            res = http_post("/api/tasks/text-to-image", body)
            task_id = res["task_id"]
            rec["task_id"] = task_id
            result = wait_task(task_id)
            rec.update(result)
            if result["status"] == "succeeded":
                rec["pinned"] = pin_outputs(result["outputs"])
                print(f"  成功，收录主页 {rec['pinned']} 张", flush=True)
            else:
                print(f"  失败: {result.get('error')}", flush=True)
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"  异常: {rec['error']}", flush=True)

        items.append(rec)
        save_log(items)

    print("==== 汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


def retry_failed() -> None:
    items = load_items()
    if not items:
        raise SystemExit("未找到运行日志，无法定位失败条目")
    targets = [i for i, r in enumerate(items) if r.get("status") != "succeeded"]
    if not targets:
        print("[retry] 无失败条目需要重跑")
        return
    print(f"[retry] 待重跑 {len(targets)} 条", flush=True)
    for n, idx in enumerate(targets, 1):
        rec = items[idx]
        layout = LAYOUTS[rec["index"] - 1]
        body = _build_body(layout)
        print(f"[retry {n}/{len(targets)}] #{rec['index']}", flush=True)
        try:
            res = http_post("/api/tasks/text-to-image", body)
            rec["task_id"] = res["task_id"]
            result = wait_task(res["task_id"])
            rec.update(result)
            if result["status"] == "succeeded":
                rec["pinned"] = pin_outputs(result["outputs"])
                print(f"  成功，收录主页 {rec['pinned']} 张", flush=True)
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"  异常: {rec['error']}", flush=True)
        save_log(items)

    print("==== 汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "check":
        warns = validate_layouts()
        print(f"[check] 共 {len(LAYOUTS)} 组布局，结构/边界校验通过。")
        if warns:
            print("重叠告警：")
            for w in warns:
                print("  -", w)
        else:
            print("无文字框重叠告警。")
    elif cmd == "run":
        run()
    elif cmd == "retry":
        retry_failed()
    else:
        raise SystemExit(f"未知命令: {cmd}")
