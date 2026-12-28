"""从第 70 步 CSV 绘制两张报告插图。需要 Pillow 和 Windows 微软雅黑。"""
import argparse
import csv
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

INK, MUTED, GRID = "#152C43", "#4C6378", "#DCE5EC"
BLUE, GREEN, ORANGE = "#526F9D", "#007E76", "#C45024"
MODES = ("仅正文", "标题＋正文")
S = 2


@cache
def font(size, bold):
    return ImageFont.truetype("msyhbd.ttc" if bold else "msyh.ttc", size * S)


class Chart:
    def __init__(self, title, subtitle):
        self.image = Image.new("RGB", (1100 * S, 558 * S), "white")
        self.draw = ImageDraw.Draw(self.image)
        self.text(40, 44, title, 30, bold=True)
        self.text(40, 88, subtitle, 18, MUTED)

    def text(self, x, y, value, size=18, color=INK, anchor="lm", bold=False):
        self.draw.text((x*S, y*S), value, font=font(size, bold), fill=color, anchor=anchor)

    def rect(self, x, y, width, height, color):
        self.draw.rectangle((x*S, y*S, (x+width)*S, (y+height)*S), fill=color)

    def dot(self, x, y, color):
        self.draw.ellipse(((x-7)*S, (y-7)*S, (x+7)*S, (y+7)*S), fill=color)

    def save(self, path):
        self.image.save(path, dpi=(300, 300))


def coverage(rows, out):
    groups = {mode: {} for mode in MODES}
    for row in rows:
        if row["预期段落"]:
            by_query = groups[row["方案"]]
            by_query.setdefault(row["题号"], []).append(row)
    n = len(groups[MODES[0]])
    c = Chart("前 K 段能找到多少道题的依据？",
              f"每组共 {n} 道有依据题，含跨资料题。两图均从 0 起算，满格为 100%。")
    for i, (mode, color) in enumerate(zip(MODES, (BLUE, GREEN))):
        c.rect(784 + 119*i, 38, 17, 17, color)
        c.text(810 + 119*i, 46, mode, 17)
    for col, label in enumerate(("至少命中一段", "找齐全部依据")):
        start = 44 + 536*col
        c.text(start, 146, label, 22, bold=True)
        for j, k in enumerate((1, 3, 5)):
            y = 213 + j*113
            c.text(start, y+16, f"Top-{k}", 19, bold=True)
            for i, (mode, color) in enumerate(zip(MODES, (BLUE, GREEN))):
                count = 0
                for records in groups[mode].values():
                    need = len(records[0]["预期段落"].split()) if col else 1
                    found = sum(int(r["是否预期"]) for r in records if int(r["排名"]) <= k)
                    count += found >= need
                x, cy = start+80, y+32*i
                c.rect(x, cy-10, 273, 20, "#EDF2F6")
                c.rect(x, cy-10, 273*count/n, 20, color)
                c.text(x+288, cy, f"{count}/{n}   {count/n:.1%}", 17, color, bold=True)
    c.save(out / "coverage.png")


def scores(rows, out):
    c = Chart("相似度高，资料就能回答吗？",
              "标题＋正文方案  /  每个圆点代表一道题的最高余弦相似度，右侧列出各组最低分与最高分。")
    x0, width = 198, 630
    for step in range(11):
        x = x0 + width*step/10
        c.rect(x, 143, 1, 317, GRID)
        c.text(x, 482, f"{step/10:.1f}", 16, MUTED, "mm")
    for y in range(145, 460, 10):
        c.rect(x0 + width*0.7, y, 2, 5, ORANGE)
    c.text(x0+width*0.7, 128, "示例阈值 0.70", 16, ORANGE, "mm", True)
    c.text(953, 128, "最高分范围", 16, MUTED, "mm")
    for i, (label, color) in enumerate(zip(("有依据", "资料缺项", "无关问题"), (GREEN, ORANGE, BLUE))):
        values = sorted(float(r["余弦相似度"]) for r in rows
                        if r["方案"] == MODES[1] and r["排名"] == "1"
                        and (r["类型"] if not r["预期段落"] else "有依据") == label)
        y = 200 + i*103
        c.text(40, y, f"{label}  {len(values)} 题", 18, color, bold=True)
        c.rect(x0, y, width, 1, GRID)
        c.text(953, y, f"{min(values):.4f}  –  {max(values):.4f}", 18, color, "mm", True)
        # 横坐标保留原分数，相邻点沿纵向错开。
        last = {}
        for v in values:
            x = x0 + width*v
            lane = next(j for j in range(len(values)) if x-last.get(j, -100) >= 16)
            last[lane] = x
            offset = ((lane+1)//2) * (16 if lane % 2 else -16)
            c.dot(x, y+offset, color)
    c.text(513, 523, "第一名的余弦相似度", 17, MUTED, "mm")
    c.save(out / "scores.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="含 rankings.csv 的实验目录")
    folder = parser.parse_args().directory
    with (folder / "rankings.csv").open(encoding="utf-8-sig", newline="") as f:
        data = list(csv.DictReader(f))
    coverage(data, folder)
    scores(data, folder)
