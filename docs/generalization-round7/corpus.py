"""Extract whole HTML articles, keeping list labels, code and table rows."""
import hashlib
import json
import os
import re
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUN = os.environ["CITETASK_STUDY_RUN"]
assert RUN.isalnum() and RUN.isascii() and RUN.startswith("NewDocs7")
TEMP = ROOT.parent / "tmp" / RUN
sys.path.insert(0, str(ROOT / "backend"))
from app.documents import split_paragraphs


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


class Article(HTMLParser):
    def __init__(self, key):
        super().__init__()
        self.target = dict(H3="articleins", H4="articleins", H5="zoomit", H6="mainText").get(
            key, "main" if key.startswith("D") else "trs_editor_view" if key[0] in "IGMC" else "refentry")
        self.root = "article" if key in ("H3", "H4") else "div"
        self.depth = self.done = self.pre = self.row = self.term = 0
        self.blocks, self.line = [], ""

    def flush(self):
        s = self.line.strip()
        if s:
            self.blocks.append(s if self.pre else re.sub(r"\s+", " ", s))
        self.line = ""

    def handle_starttag(self, t, attrs):
        a = dict(attrs)
        if self.done:
            return
        if t == self.root and (self.depth or a.get("id") == self.target
                               or self.target in a.get("class", "").split()):
            self.depth += 1
        if not self.depth:
            return
        if t == "tr":
            self.flush()
            self.row = 1
        if self.row:
            if t in ("td", "th"):
                if self.row > 1:
                    self.line = self.line.rstrip() + " | "
                self.row += 1
            elif t in ("p", "br"):
                self.line += " "
            return
        if t == "dt":
            self.flush()
            self.term = 1
        if t in ("p", "pre", "li", "h1", "h2", "h3", "h4", "h5"):
            if self.term and t == "p":
                self.line = self.line.strip() + " "
                self.term = 0
            else:
                self.flush()
        if t == "br":
            self.line += " "
        if t == "pre":
            self.pre = 1

    def handle_endtag(self, t):
        if not self.depth:
            return
        if t == self.root:
            self.depth -= 1
            if not self.depth:
                self.flush()
                self.done = 1
        if t == "tr":
            self.row = 0
        if not self.row and t in ("tr", "p", "dd", "li", "pre", "h1", "h2", "h3", "h4", "h5"):
            self.flush()
            self.term = 0
        if t == "pre":
            self.pre = 0

    def handle_data(self, data):
        if self.depth:
            self.line += data


def extract(k, raw):
    html = raw.decode("utf-8-sig")
    p = Article(k)
    p.feed(re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", html, flags=re.S | re.I))
    assert p.done and len(p.blocks) > 5, (k, p.depth, len(p.blocks))
    if k == "H5":
        p.blocks = p.blocks[:next(i for i,b in enumerate(p.blocks) if "【纠错】" in b)]
    if k == "H6":
        p.blocks = [b for b in p.blocks if b != "sdzc_bmts_zwtg_01"]
    return "\n\n".join(p.blocks), html


def load(source):
    k = source["key"]
    raw = (TEMP / (k+".html")).read_bytes()
    body, _ = extract(k, raw)
    parts = split_paragraphs(body)
    assert sha(body) == source["text_sha256"] and len(parts) == source["chunks"], k
    if sha(raw) != source["html_sha256"]:
        print(k, "网页外壳有变化，正文摘要一致")
    return body, parts


if __name__ == "__main__":
    TEMP.mkdir(exist_ok=True)
    manifest = HERE / "sources.json"
    if not manifest.exists():
        sources = []
        for k, title, url in json.loads((TEMP/"seed.json").read_bytes()):
            raw = (TEMP/(k+".html")).read_bytes()
            body, html = extract(k, raw)
            version = re.search(r"last updated in ([\d.]+)", html)[1] if k.startswith("D") else title
            parts = split_paragraphs(body)
            sources.append(dict(key=k, title=title, url=url, version=version, fetched="2026-12-30",
                                split="blind" if k[0] in "HD" else "main", chars=len(body),
                                chunks=len(parts), html_sha256=sha(raw), text_sha256=sha(body)))
        manifest.write_text(json.dumps(sources, ensure_ascii=False, indent=2), encoding="utf8")
    for s in json.loads(manifest.read_bytes()):
        key = s["key"]
        file = TEMP / (key+".html")
        if not file.exists():
            subprocess.run(["curl.exe", "-fsSL", "--retry", "2", "--max-time", "60",
                            s["url"], "-o", str(file)], check=True)
        body, parts = load(s)
        print(key, len(parts), len(body), body[:35], body[-43:])
        (TEMP/(key+".txt")).write_text("\n".join(
            f"{key}.{i} {v.replace(chr(10),' / ')}" for i,v in enumerate(parts,1)),encoding="utf8")

