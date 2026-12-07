#!/usr/bin/env python3
"""Report candidate prose risks in Chinese academic drafts without rewriting.

The read-only scanner is academically adapted from the user-owned
official-writing lint framework.  It preserves the Finding model,
standard-library DOCX reading, protected spans, and text/JSON reporting while
replacing official-document rules with academic-writing checks.

Matches and frequencies are review candidates, not proof that text is wrong or
AI-generated.  Semantic decisions and any local rewrite belong to the model or
author after reading the evidence and surrounding argument.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable
from xml.etree import ElementTree


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    column: int
    severity: str
    category: str
    pattern_id: str
    match: str
    count: int
    excerpt: str
    advice: str


class InputReadError(Exception):
    """Raised when an input cannot be read as usable text."""


Pattern = tuple[str, str, str, str, str]

PAIRED_SKELETON_THRESHOLDS: dict[str, tuple[int, float]] = {
    "not-but": (2, 0.3),
    "not-rather-but": (3, 0.8),
    "rather-than": (3, 0.5),
    "not-only": (3, 0.8),
    "not-only-also": (2, 0.3),
    "both-and": (3, 0.8),
    "two-sides": (2, 0.3),
}

PAIRED_SKELETONS: tuple[Pattern, ...] = (
    (
        "low",
        "semantic-review",
        "not-but",
        r"不是[^。！？；;\n]{0,80}而是",
        "回读前文与材料，判断被否定对象是否真实存在、两项是否构成对照。",
    ),
    (
        "low",
        "semantic-review",
        "not-rather-but",
        r"并非[^。！？；;\n]{0,80}而是",
        "核对是否为必要概念辨析或真实反驳；单次命中不直接改写。",
    ),
    (
        "low",
        "semantic-review",
        "rather-than",
        r"而不是",
        "核对前文是否提出替代项，避免无依据的先否定后肯定。",
    ),
    (
        "low",
        "semantic-review",
        "not-only",
        r"不仅[^。！？；;\n]{0,80}(?:还|而且|更)",
        "核对两项是否存在真实递进关系以及证据是否同时支持。",
    ),
    (
        "low",
        "semantic-review",
        "not-only-also",
        r"不但[^。！？；;\n]{0,80}而且",
        "核对两项是否存在真实递进关系以及证据是否同时支持。",
    ),
    (
        "low",
        "semantic-review",
        "both-and",
        r"既[^。！？；;\n]{0,80}又",
        "核对并列项是否各有材料落点；真实并列应保留。",
    ),
    (
        "low",
        "semantic-review",
        "two-sides",
        r"一方面[^。！？；;\n]{0,120}另一方面",
        "核对是否为真实的两个分析面向，而非机械制造平衡。",
    ),
)

SEMANTIC_PATTERNS: tuple[Pattern, ...] = (
    (
        "low",
        "semantic-review",
        "macro-opener",
        r"随着(?:经济社会|科技|数字经济|人工智能|互联网|社会)?(?:的)?(?:不断|快速|深入|蓬勃)发展",
        "删去空泛宏观时代起手帽，直接切入本文研究问题、对象与切入点。",
    ),
    (
        "low",
        "claim-strength-review",
        "obviousness-claim",
        r"(?:毋庸置疑|不言而喻|显而易见)",
        "核对该强判断是否由证据支持，不能用提示语替代论证。",
    ),
    (
        "low",
        "semantic-review",
        "ai-cliche-filler",
        r"不难发现|毋庸讳言|总而言之|整体而言|从某种意义上(?:来)?说|尤为重要的是|双刃剑",
        "真实论文极少使用此类提示套话或抽象比喻；改用直接陈述或具体机制对比。",
    ),
    (
        "low",
        "claim-strength-review",
        "inflated-significance",
        r"(?:这|这一(?:发现|结果|现象))[^。！？\n]{0,24}(?:充分)?(?:说明|表明)[^。！？\n]{0,36}(?:重要意义|重要价值|深远影响)",
        "核对结论强度和实际作用对象，避免从有限材料直接拔高意义。",
    ),
    (
        "low",
        "claim-strength-review",
        "elevated-cliche-tail",
        r"谱写[^。！？\n]{0,18}新篇章|注入(?:了)?(?:强劲|强大|澎湃|源源不断的)?(?:动力|动能|活力)|(?:充分|生动|深刻)?(?:彰显了|折射出|凸显了)[^。！？\n]{0,24}(?:决心|价值|魅力|底色|精神|格局)",
        "删去空壳拔高尾句，论断到位即停或落回具体实证含义。",
    ),
)

VAGUE_ATTRIBUTION_RE = re.compile(
    r"(?:既有研究|已有研究|相关研究|有研究|学界普遍|有学者)(?:表明|显示|指出|认为)"
)
SENTENCE_CITATION_RE = re.compile(
    r"\[(?:\d+(?:\s*[-–—,，]\s*\d+)*)\]"
    r"|\\cite[a-z*]*\{"
    r"|[（(][^）()\n]{1,48}(?:19|20)\d{2}[a-z]?[）)]"
)

DELIVERY_PATTERNS: tuple[Pattern, ...] = (
    (
        "high",
        "production-residue",
        "model-identity",
        r"作为(?:一个)?\s*AI|我是(?:一个)?\s*AI|(?:本文|本稿|本报告|以上内容|以下内容)(?:系|是|均)?[^。\n]{0,8}由\s*AI\s*(?:起草|生成|辅助生成)|as an ai(?: language)? model",
        "删除模型身份或生成来源旁白；诚信披露应服从用户和机构要求另行处理。",
    ),
    (
        "high",
        "production-residue",
        "thought-process",
        r"我的(?:思路|推理|分析)|(?:思考|推理)过程(?:如下|是|：|:)|内部推理|接下来我会|我将根据(?:用户|你的)要求",
        "删除思考过程和起草动作说明，只保留学术文本。",
    ),
    (
        "high",
        "production-residue",
        "english-thought-fragment",
        r"^\s*(?:analysis\s*[:：]|reasoning\s*[:：]|we need(?: to)?\b|i need(?: to)?\b|i will\s+(?:draft|write|revise|produce|prepare|review|analy[sz]e|edit|summari[sz]e)\b|let['’]?s\b|the user (?:asked|asks|wants|requested)\b|given the (?:user|prompt|materials?|context)\b)[^\n]{0,160}",
        "删除混入正文的英文推理或元指令碎片。",
    ),
    (
        "medium",
        "production-residue",
        "material-reading-narration",
        r"(?:从|根据|按)(?:现有|已有|已给|所给|目前|当前|用户(?:已)?提供的)(?:资料|材料|信息|内容|数据|素材)(?:来)?看[，,：:]?|受(?:当前|现有|已有|本轮|本次)?(?:资料|材料|信息|数据|素材)(?:范围|口径)?(?:所限|限制)|(?:本次|本轮)(?:数据|统计|材料)?(?:仅|只)(?:反映|说明|体现)(?:当期|当前|部分|现有|单一)[^，,；;。！？\n]{1,20}",
        "删除“看材料写稿”式旁白，或改写为写明具体数据源与样本时段的学术口径交代。",
    ),
    (
        "high",
        "production-residue",
        "delivery-preface",
        r"(?:以下|下面)(?:为|是)(?:按[^。\n]{0,16}要求)?(?:修改后|修订后|调整后|最终)?(?:的)?(?:正文|稿件|文稿)",
        "删除交付前言，直接输出正文。",
    ),
    (
        "high",
        "production-residue",
        "version-audience-label",
        r"给领导看的|不用于\s*AIGC\s*检测|(?:以下|本稿|本版|当前(?:稿件|文本)?|交付(?:稿|文本)?)[^。\n]{0,16}(?:脱敏版|修改版|修订版)",
        "核对是否为用户明确要求显示的正式标识；否则移出成品正文。",
    ),
    (
        "medium",
        "production-residue",
        "version-label-candidate",
        r"(?<!第[一二三四五六七八九十\d]版)(?<!量表)(?<!手册)(?<!中文版)(?:脱敏版|修改版|修订版)",
        "该词可能是研究材料的正式版本名，也可能是制作标签；结合对象和用户要求判断。",
    ),
    (
        "high",
        "production-residue",
        "internal-gate",
        r"(?:已|已经|现已)?通过(?:内容|质量|交付|发布)门禁|内部(?:校验|审校)(?:结果|通过|完成)|(?:本轮|本次|规则|技能|Skill|reference)\s*(?:路由|加载)(?:结果|过程|文件)|(?:writer|verifier)_[A-Za-z0-9_-]+|(?:独立\s*verifier|writer\s*与\s*verifier)\s*(?:输出|结果|模型|编号|上下文)|(?:测试样本|测试用例)(?:用于验证(?:本\s*Skill|提示词)|通过(?:内容|质量|交付)?(?:门禁|校验))|(?:系统|内部|本\s*Skill)\s*提示词(?:检查|规则|内容)",
        "删除内部门禁、路由、测试或模型编排信息。",
    ),
    (
        "medium",
        "production-residue",
        "self-certification",
        r"不新增原文外事实|不超出(?:已给|现有)?事实|不改变(?:事实|引用|术语|论断强度)",
        "核对是否在复述写作规则；必要的研究范围限制应改成学术表述并就近放置。",
    ),
    (
        "medium",
        "tail-note",
        "small-print-tail",
        r"(?:以上|上述)(?:内容|说明)[^。\n]{0,32}(?:不作为(?:结论|依据)|仅供参考)|(?:小字说明|免责声明|边界说明)[：:][^\n]{0,100}",
        "核对是否为重复兜底或制作型小字说明；真实研究限制应融入对应论断。",
    ),
)

# Final-body candidates for negative wrap-up tails.  Loaded only in body-only and
# body-with-suggestions modes so that quoted materials, review output and the
# suggestion section are never scanned as final-body text.  Findings are candidates
# for semantic review; genuine research limits and necessary boundaries are kept.
FINAL_BODY_PATTERNS: tuple[Pattern, ...] = (
    (
        "medium",
        "semantic-review",
        "unresolved-state-tail",
        r"(?:尚未|仍未|暂未|还未|尚不|未(?![对就经按在]))[^。！？；\n]{0,24}"
        r"(?:形成|作出|达成)[^。！？；\n]{0,28}"
        r"(?:结论|定论|共识|一致意见)(?=[。！？]|\s|$)",
        "若为泛化未决状态：保留未决含义，直接写具体研究事项与当前研究状态；"
        "无论证作用则删除。针对具体对象的真实研究限制应保留。",
    ),
    (
        "medium",
        "semantic-review",
        "protective-negative-inference",
        r"(?:(?:尚|仍|还|目前)(?:不能|无法|不足以)|(?:不能|无法|不足以)\s*(?:仅凭|单凭|据此|直接据此|由此))[^。！？；\n]{0,70}"
        r"(?:推定|判定|认定|判断|说明|证明|得出|确定)"
        r"|(?:不能|无法|不足以)(?:直接|简单|充分|完全|立即|据此|由此|作出|做出)?(?:推定|判定|认定|判断|说明|证明)"
        r"(?:[^。！？；\n]{0,50}(?:推定|判定|认定|判断|说明|证明|得出|确定))?"
        r"|(?:尚|仍|还|目前)?(?:不能|无法|不足以)[^，,。！？；\n]{0,40}形成[^，,。！？；\n]{0,24}(?:结论|定论|共识)"
        r"|(?:尚|仍|还|目前)?(?:不能|无法|不足以)[^，,。！？；\n]{0,40}作为[^，,。！？；\n]{0,20}依据",
        "回读前文与材料：针对具体对象的真实研究限制应保留；只在无对象泛化、"
        "成簇复现或段末兜底时考虑改为事项与状态的直接陈述。",
    ),
    (
        "low",
        "semantic-review",
        "negative-boundary-tail",
        r"[，；](?:但|但这|这|也|并|同时|并且|而且)?(?:也|并)?不(?:直接)?"
        r"(?:代表|等同于|意味着|构成)[^。！？\n]{2,70}(?=[。！？]|\s|$)",
        "相关不等于因果等真实边界应保留；只复核无对象泛化或成簇复现的句末否定收束。",
    ),
)

FORMAT_PATTERNS: tuple[Pattern, ...] = (
    (
        "medium",
        "punctuation",
        "repeated-punctuation",
        r"([，。；：！？、])\1+",
        "检查重复标点；引用、公式或原样材料中的符号可保留。",
    ),
    (
        "medium",
        "punctuation",
        "conflicting-punctuation",
        r"[，；：。][。；，]|[！？][，；：。]",
        "检查相邻标点是否误叠。",
    ),
    (
        "low",
        "punctuation",
        "halfwidth-cn-punctuation",
        r"[\u4e00-\u9fff][,;:!?][\u4e00-\u9fff]",
        "中文句内通常使用全角标点；英文题名、公式和引用格式除外。",
    ),
    (
        "low",
        "punctuation",
        "space-before-punctuation",
        r"[ \t\u3000]+[，。；：！？]",
        "检查中文标点前是否误留空格。",
    ),
    (
        "medium",
        "format",
        "emoji",
        r"[\U0001F300-\U0001FAFF]",
        "论文正文通常不使用 Emoji；研究对象原文或编码材料除外。",
    ),
    (
        "medium",
        "format",
        "jiezhi-redundancy",
        r"截至到",
        "“截至”已含“到”义，通常写作“截至+时间点”或“截止到+时间点”。",
    ),
    (
        "low",
        "format",
        "missing-subject-through-make",
        r"(?:^|[。！？；\n]\s*)(?:通过|经过|由于)[^，,。！？；\n]{4,40}[，,]\s*(?:使|使得|让|令)",
        "核对“通过/由于……，使/让……”句式是否缺主语，必要时删去两者之一。",
    ),
)

# Empirical word thresholds calibrated on 173k chars of real Chinese core journal papers.
# Natural connectors ("因此/进一步/协同/本研究") keep real-paper headroom; AI-heavy
# fillers ("此外/与此同时/不仅如此/由此可见/本质上/换言之/总体而言/抓手/痛点") use tight ceilings.
FREQUENCY_TERMS: dict[str, tuple[int, str]] = {
    "此外": (3, "discourse-marker"),
    "同时": (4, "discourse-marker"),
    "与此同时": (2, "discourse-marker"),
    "不仅如此": (2, "discourse-marker"),
    "因此": (4, "discourse-marker"),
    "进一步": (3, "discourse-marker"),
    "综上所述": (2, "discourse-marker"),
    "由此可见": (2, "discourse-marker"),
    "换言之": (2, "discourse-marker"),
    "需要指出的是": (2, "metadiscourse"),
    "值得注意的是": (2, "metadiscourse"),
    "总体而言": (2, "metadiscourse"),
    "本质上": (2, "metadiscourse"),
    "某种程度上": (2, "hedge-cliche"),
    "本文将": (3, "metadiscourse"),
    "本研究": (6, "metadiscourse"),
    "不应": (3, "negation"),
    "不宜": (3, "negation"),
    "不能": (4, "negation"),
    "并非": (3, "negation"),
    "赋能": (3, "abstract-term"),
    "协同": (5, "abstract-term"),
    "路径": (6, "academic-term"),
    "框架": (5, "academic-term"),
    "范式": (5, "academic-term"),
    "系统性": (4, "abstract-term"),
    "抓手": (2, "jargon"),
    "痛点": (2, "jargon"),
    "堵点": (2, "jargon"),
    "颗粒度": (2, "jargon"),
    "倒逼": (2, "jargon"),
    "多措并举": (2, "jargon"),
    "靶向发力": (2, "jargon"),
}

# Approximate per-1,000-character density ceilings calibrated to real published papers.
FREQUENCY_DENSITY_PER_1K: dict[str, float] = {
    "此外": 0.9,
    "同时": 1.5,
    "与此同时": 0.5,
    "不仅如此": 0.3,
    "因此": 2.2,
    "进一步": 1.8,
    "综上所述": 0.4,
    "由此可见": 0.4,
    "换言之": 0.4,
    "需要指出的是": 0.4,
    "值得注意的是": 0.6,
    "总体而言": 0.4,
    "本质上": 0.4,
    "某种程度上": 0.3,
    "本文将": 1.5,
    "本研究": 3.0,
    "不应": 2.0,
    "不宜": 2.0,
    "不能": 2.5,
    "并非": 2.0,
    "赋能": 1.2,
    "协同": 2.2,
    "路径": 2.3,
    "框架": 1.5,
    "范式": 2.5,
    "系统性": 1.1,
    "抓手": 0.5,
    "痛点": 0.5,
    "堵点": 0.5,
    "颗粒度": 0.5,
    "倒逼": 0.5,
    "多措并举": 0.5,
    "靶向发力": 0.5,
}

DELIVERY_MODES = ("generic", "body-only", "body-with-suggestions", "review-only")
SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3}
HEADING_NUMBER_PREFIX = (
    r"(?:第[一二三四五六七八九十百\d]+[章节部分]\s*"
    r"|(?:[一二三四五六七八九十]+|\d+(?:\.\d+)*)(?:[、.．]\s*|\s+))"
)
REFERENCE_HEADING = re.compile(
    rf"^\s*(?:#{{1,6}}\s*)?{HEADING_NUMBER_PREFIX}?"
    r"(?:(?:主要)?参\s*考\s*文\s*献(?:\s*[（(][^）)\n]{0,20}[）)])?(?:\s*列表)?|references|bibliography)"
    r"\s*[:：]?\s*$",
    re.IGNORECASE,
)
POST_REFERENCE_HEADING = re.compile(
    rf"^\s*(?:#{{1,6}}\s*)?{HEADING_NUMBER_PREFIX}?"
    r"(?:附\s*录(?:\s*[A-Za-zＡ-Ｚａ-ｚ0-9一二三四五六七八九十]+)?(?:\s+[^\t.\n]{1,24})?"
    r"|appendices|appendix(?:\s+[A-Z0-9]+)?|致\s*谢|acknowledg(?:e)?ments|后\s*记"
    r"|作者简介|个人简历|(?:攻读|在学|在读)(?:学位|硕士|博士)?期间[^\t\n]{0,30}|补充与修改建议)"
    r"\s*[:：]?\s*$",
    re.IGNORECASE,
)
SUGGESTION_HEADING = re.compile(r"^\s*(?:#{1,6}\s*)?补充与修改建议\s*$")
LIST_OR_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s+|[-*+]\s+|•\s+|\d+[.)、]\s+|\d+(?:\.\d+){1,3}\s+\S"
    r"|第[一二三四五六七八九十百\d]+[章节部分]\s+|[一二三四五六七八九十]+、)"
)
# Each gap starts with punctuation or whitespace, never a digit.  Requiring a
# gap between digit runs avoids ambiguous partitions on malformed long markers.
NUMERIC_CITATION_GAP = r"(?:[-–—,，]\s*|\s+(?:[-–—,，]\s*)?)"
LATEX_ENVIRONMENT = re.compile(r"\\(?P<action>begin|end)\{(?P<name>[A-Za-z]+\*?)\}")
LATEX_LITERAL_ENVIRONMENTS = frozenset(
    {"verbatim", "verbatim*", "Verbatim", "BVerbatim", "LVerbatim", "SaveVerbatim", "lstlisting", "minted", "comment"}
)
LATEX_PROTECTED_ENVIRONMENTS = LATEX_LITERAL_ENVIRONMENTS | frozenset(
    {
        "math", "displaymath", "equation", "equation*", "eqnarray", "eqnarray*",
        "align", "align*", "alignat", "alignat*", "flalign", "flalign*",
        "gather", "gather*", "multline", "multline*", "aligned", "alignedat",
        "gathered", "split", "cases", "matrix", "pmatrix", "bmatrix", "Bmatrix",
        "vmatrix", "Vmatrix", "smallmatrix", "array", "tabular", "tabular*",
        "tikzpicture", "quote", "quotation", "thebibliography",
    }
)
PROTECTED_INLINE = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"`[^`\n]+`",
        r"\$[^$\n]+\$",
        r"\\\([^\n]*?\\\)",
        r"\\\[[^\n]*?\\\]",
        r"\\(?:cite|ref|eqref|label|url)\{[^{}\n]+\}",
        r"https?://[^\s<>，。；：！？、“”‘’（）【】]+",
        r"\b(?:doi:\s*)?10\.\d{4,9}/[-._;()/:A-Z0-9]+",
        r"\b[\w.+-]+@[\w.-]+\.[A-Z]{2,}\b",
        rf"\[\d+(?:{NUMERIC_CITATION_GAP}\d+)*{NUMERIC_CITATION_GAP}?\]",
        r"\[[A-Za-z][A-Za-z0-9_:-]{2,39}\](?!\()",
        r"[（(][^()（）\n]{0,36}(?:19|20)\d{2}[a-z]?[^()（）\n]{0,16}[）)]",
        r"[A-Za-z]:\\[^\s，。；：！？<>]+|(?<![\w\u4e00-\u9fff])/(?:[^/\s，。；：！？<>]+/)+[^/\s，。；：！？<>]+",
    )
)
ENGLISH_APOSTROPHE = re.compile(r"(?<=[A-Za-z0-9])’(?=[A-Za-z0-9]|\s|[,.;:)!?])")
COMPOUND_TONGSHI_SUFFIX = re.compile(r"^(?:代|期|性|段|间|刻)")


def _collect_docx_paragraph_text(element: ElementTree.Element, pieces: list[str]) -> None:
    for child in element:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag in ("Fallback", "txbxContent"):
            continue
        if tag == "t" and child.text:
            pieces.append(child.text)
        elif tag == "br":
            pieces.append("\n")
        elif tag == "tab":
            pieces.append("\t")
        else:
            _collect_docx_paragraph_text(child, pieces)


def _walk_docx_paragraphs(element: ElementTree.Element, paragraphs: list[str]) -> None:
    for child in element:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "Fallback":
            continue
        if tag == "p":
            pieces: list[str] = []
            _collect_docx_paragraph_text(child, pieces)
            paragraphs.append("".join(pieces))
            # Also collect paragraphs inside any nested textboxes once, without duplicating Fallback
            for sub in child:
                if sub.tag.rsplit("}", 1)[-1] != "Fallback":
                    _walk_docx_paragraphs(sub, paragraphs)
        else:
            _walk_docx_paragraphs(child, paragraphs)


def read_docx(path: Path) -> str:
    """Read main DOCX body and table/textbox paragraphs, excluding headers, footers, footnotes, and comments."""
    try:
        with zipfile.ZipFile(path) as archive:
            if "word/document.xml" not in archive.namelist():
                raise InputReadError(f"DOCX 缺少正文 XML: {path}")
            root = ElementTree.fromstring(archive.read("word/document.xml"))
    except FileNotFoundError as exc:
        raise InputReadError(f"文件不存在: {path}") from exc
    except zipfile.BadZipFile as exc:
        raise InputReadError(f"文件损坏或不是有效 DOCX: {path}") from exc
    except ElementTree.ParseError as exc:
        raise InputReadError(f"DOCX 正文 XML 无法解析: {path}") from exc
    except OSError as exc:
        raise InputReadError(f"无法读取 DOCX: {path}: {exc}") from exc

    paragraphs: list[str] = []
    _walk_docx_paragraphs(root, paragraphs)
    return "\n".join(paragraphs)


def read_text(path_arg: str, encoding: str | None) -> tuple[str, str]:
    if path_arg == "-":
        return "<stdin>", sys.stdin.read()

    path = Path(path_arg)
    if path.suffix.lower() == ".docx":
        return str(path), read_docx(path)
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise InputReadError(f"文件不存在: {path}") from exc
    except PermissionError as exc:
        raise InputReadError(f"无权限读取文件: {path}") from exc
    except OSError as exc:
        raise InputReadError(f"无法读取文件: {path}: {exc}") from exc

    encodings = [encoding] if encoding else ["utf-8-sig", "utf-8", "gb18030"]
    for candidate in encodings:
        if not candidate:
            continue
        try:
            return str(path), raw.decode(candidate)
        except (LookupError, UnicodeDecodeError):
            continue
    raise InputReadError(f"无法按指定或常用中文编码解码文件: {path}")


def mark(mask: list[bool], start: int, end: int) -> None:
    for index in range(max(0, start), min(len(mask), end)):
        mask[index] = True


def protected_masks(lines: list[str]) -> list[list[bool]]:
    """Mark code, quotations, references, citations, formulas, URLs, and paths."""
    masks = [[False] * len(line) for line in lines]

    in_fence = False
    in_display_math = False
    latex_environments: list[str] = []
    in_references = False
    for line_index, line in enumerate(lines):
        stripped = line.strip()
        if in_references and POST_REFERENCE_HEADING.match(stripped):
            in_references = False
        if REFERENCE_HEADING.match(stripped):
            in_references = True
        if in_references:
            mark(masks[line_index], 0, len(line))
            continue

        if stripped.startswith(("```", "~~~")):
            mark(masks[line_index], 0, len(line))
            in_fence = not in_fence
            continue
        if in_fence:
            mark(masks[line_index], 0, len(line))
            continue

        # Body containers (document, abstract, lists, etc.) leave their prose
        # visible.  Only known non-prose environments protect their contents.
        position = 0
        for environment in LATEX_ENVIRONMENT.finditer(line):
            action = environment.group("action")
            name = environment.group("name")
            if latex_environments:
                mark(masks[line_index], position, environment.end())
                if action == "end" and name == latex_environments[-1]:
                    latex_environments.pop()
                elif (
                    action == "begin"
                    and name in LATEX_PROTECTED_ENVIRONMENTS
                    and latex_environments[-1] not in LATEX_LITERAL_ENVIRONMENTS
                ):
                    latex_environments.append(name)
            else:
                mark(masks[line_index], environment.start(), environment.end())
                if action == "begin" and name in LATEX_PROTECTED_ENVIRONMENTS:
                    latex_environments.append(name)
            position = environment.end()
        if latex_environments:
            mark(masks[line_index], position, len(line))
        if masks[line_index] and all(masks[line_index]):
            continue

        # Formula and quote delimiters inside an already protected environment
        # must not open or close a protection span in the surrounding prose.
        available = visible_line(line, masks[line_index])
        if in_display_math:
            mark(masks[line_index], 0, len(line))
            if "$$" in available:
                in_display_math = False
            continue
        if available.count("$$") % 2 == 1:
            first = available.find("$$")
            mark(masks[line_index], first, len(line))
            in_display_math = True
        elif "$$" in available:
            position = 0
            while True:
                left = available.find("$$", position)
                if left == -1:
                    break
                right = available.find("$$", left + 2)
                if right == -1:
                    break
                mark(masks[line_index], left, right + 2)
                position = right + 2

    quote_pairs = {"“": "”", "‘": "’", '"': '"', "「": "」", "『": "』", "《": "》"}

    def has_unpaired_future_close(start_line: int, symbol: str, close: str) -> bool:
        if symbol == "《":
            return False
        for future_index in range(start_line + 1, min(len(lines), start_line + 9)):
            fline = visible_line(lines[future_index], masks[future_index])
            if symbol == close:
                if fline.count(close) >= 2:
                    return False
                if close in fline:
                    return True
            else:
                close_pos = fline.find(close)
                open_pos = fline.find(symbol)
                if open_pos != -1 and (close_pos == -1 or open_pos < close_pos):
                    return False
                if close_pos != -1:
                    return True
        return False

    active_close: str | None = None
    for line_index, line in enumerate(lines):
        if masks[line_index] and all(masks[line_index]):
            continue
        available = visible_line(line, masks[line_index])
        index = 0
        while index < len(line):
            if active_close is not None:
                right = available.find(active_close, index)
                if right == -1:
                    mark(masks[line_index], index, len(line))
                    break
                mark(masks[line_index], index, right + 1)
                index = right + 1
                active_close = None
                continue

            openings = [(available.find(symbol, index), symbol) for symbol in quote_pairs]
            openings = [(position, symbol) for position, symbol in openings if position != -1]
            if not openings:
                break
            left, symbol = min(openings)
            close = quote_pairs[symbol]
            right = available.find(close, left + 1)
            if right != -1:
                mark(masks[line_index], left, right + 1)
                index = right + 1
                continue
            if has_unpaired_future_close(line_index, symbol, close):
                mark(masks[line_index], left, len(line))
                active_close = close
                break
            index = left + 1

    for line_index, line in enumerate(lines):
        for pattern in PROTECTED_INLINE:
            for match in pattern.finditer(line):
                mark(masks[line_index], match.start(), match.end())
    return masks


def visible_line(line: str, mask: list[bool]) -> str:
    # A one-character newline sentinel preserves columns while stopping patterns
    # that explicitly exclude line breaks from crossing protected material.
    return "".join("\n" if protected else character for character, protected in zip(line, mask))


def excerpt(line: str, start: int, end: int) -> str:
    left = max(0, start - 28)
    right = min(len(line), end + 28)
    return re.sub(r"\s+", " ", line[left:right].strip())


def body_limit(lines: list[str], delivery_mode: str) -> int:
    if delivery_mode != "body-with-suggestions":
        return len(lines)
    for index, line in enumerate(lines):
        if SUGGESTION_HEADING.match(line.strip()):
            return index
    return len(lines)


def add_pattern_findings(
    findings: list[Finding],
    path_label: str,
    lines: list[str],
    visible: list[str],
    patterns: tuple[Pattern, ...],
    line_limit: int,
) -> None:
    compiled = [(severity, category, pattern_id, re.compile(regex, re.IGNORECASE), advice)
                for severity, category, pattern_id, regex, advice in patterns]
    for line_index, candidate in enumerate(visible[:line_limit]):
        for severity, category, pattern_id, regex, advice in compiled:
            for match in regex.finditer(candidate):
                findings.append(
                    Finding(
                        path=path_label,
                        line=line_index + 1,
                        column=match.start() + 1,
                        severity=severity,
                        category=category,
                        pattern_id=pattern_id,
                        match=lines[line_index][match.start() : match.end()],
                        count=1,
                        excerpt=excerpt(lines[line_index], match.start(), match.end()),
                        advice=advice,
                    )
                )


def vague_attribution_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
) -> list[Finding]:
    """Flag vague attributions unless the enclosing sentence already contains a citation."""
    findings: list[Finding] = []
    for line_index, candidate in enumerate(visible[:line_limit]):
        raw_line = lines[line_index]
        for match in VAGUE_ATTRIBUTION_RE.finditer(candidate):
            if not match.group(0).startswith("学界普遍"):
                left = max(
                    raw_line.rfind(sep, 0, match.start())
                    for sep in ("。", "！", "？", "；")
                )
                sent_start = left + 1 if left != -1 else 0
                right_candidates = [
                    idx for sep in ("。", "！", "？", "；")
                    if (idx := raw_line.find(sep, match.end())) != -1
                ]
                sent_end = min(right_candidates) + 1 if right_candidates else len(raw_line)
                if SENTENCE_CITATION_RE.search(raw_line[sent_start:sent_end]):
                    continue
            findings.append(
                Finding(
                    path=path_label,
                    line=line_index + 1,
                    column=match.start() + 1,
                    severity="medium",
                    category="evidence-review",
                    pattern_id="vague-attribution",
                    match=raw_line[match.start() : match.end()],
                    count=1,
                    excerpt=excerpt(raw_line, match.start(), match.end()),
                    advice="核对相邻引用与来源层级；无可回查来源时不要保留模糊背书。",
                )
            )
    return findings


def paired_skeleton_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
) -> list[Finding]:
    """Flag repeated contrast/parallel skeletons using length-calibrated thresholds."""
    findings: list[Finding] = []
    visible_chars = sum(len(re.sub(r"\s+", "", line)) for line in visible[:line_limit])
    for severity, category, pattern_id, regex_text, advice in PAIRED_SKELETONS:
        min_count, per_1k = PAIRED_SKELETON_THRESHOLDS.get(pattern_id, (3, 0.8))
        compiled = re.compile(regex_text, re.IGNORECASE)
        hits: list[tuple[int, int, int]] = []
        for line_index, candidate in enumerate(visible[:line_limit]):
            for match in compiled.finditer(candidate):
                hits.append((line_index, match.start(), match.end()))
        if len(hits) < min_count:
            continue
        if visible_chars >= 1000 and len(hits) * 1000 <= visible_chars * per_1k:
            continue
        first_line, start, end = hits[0]
        findings.append(
            Finding(
                path=path_label,
                line=first_line + 1,
                column=start + 1,
                severity=severity,
                category=category,
                pattern_id=pattern_id,
                match=lines[first_line][start:end],
                count=len(hits),
                excerpt=excerpt(lines[first_line], start, end),
                advice=f"全文可见区成簇出现 {len(hits)} 次；{advice}",
            )
        )
    return findings


def frequency_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
) -> list[Finding]:
    findings: list[Finding] = []
    visible_chars = sum(len(re.sub(r"\s+", "", line)) for line in visible[:line_limit])
    for term, (threshold, kind) in FREQUENCY_TERMS.items():
        per_1k = FREQUENCY_DENSITY_PER_1K.get(term, float(threshold))
        positions: list[tuple[int, int]] = []
        for line_index, line in enumerate(visible[:line_limit]):
            start = 0
            while True:
                column = line.find(term, start)
                if column == -1:
                    break
                if term == "同时" and COMPOUND_TONGSHI_SUFFIX.match(line[column + len(term) :]):
                    start = column + len(term)
                    continue
                positions.append((line_index, column))
                start = column + len(term)
        if len(positions) < threshold:
            continue
        if visible_chars >= 1000 and len(positions) * 1000 <= visible_chars * per_1k:
            continue
        line_index, column = positions[0]
        density_note = (
            f"（约 {len(positions) * 1000.0 / visible_chars:.1f} 次/千字）"
            if visible_chars >= 1000
            else ""
        )
        findings.append(
            Finding(
                path=path_label,
                line=line_index + 1,
                column=column + 1,
                severity="low",
                category="frequency-review",
                pattern_id=f"term-{kind}",
                match=term,
                count=len(positions),
                excerpt=excerpt(lines[line_index], column, column + len(term)),
                advice=(
                    f"全文可见区出现 {len(positions)} 次{density_note}；结合章节功能判断是否为必要术语、"
                    "真实衔接或机械复现，不按阈值自动换词。"
                ),
            )
        )
    return findings


def paragraph_blocks(visible: list[str], line_limit: int) -> list[tuple[int, str, int]]:
    blocks: list[tuple[int, str, int]] = []
    current: list[str] = []
    start_line = 1
    section = 0

    def flush() -> None:
        nonlocal current
        if current:
            blocks.append((start_line, "".join(current), section))
            current = []

    for line_index, line in enumerate(visible[:line_limit], start=1):
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if LIST_OR_HEADING.match(stripped) or stripped.startswith("|"):
            flush()
            section += 1
            continue
        if not current:
            start_line = line_index
        current.append(stripped)
    flush()
    return blocks


def content_tokens(text: str) -> set[str]:
    compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text)
    if len(compact) < 24:
        return set()
    return {
        compact[index : index + width]
        for width in (2, 3)
        for index in range(len(compact) - width + 1)
    }


def structure_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
) -> list[Finding]:
    findings: list[Finding] = []
    blocks = paragraph_blocks(visible, line_limit)

    starts: dict[str, list[int]] = {}
    for line_no, text, _ in blocks:
        compact = re.sub(r"^[^\u4e00-\u9fffA-Za-z0-9]+", "", text)
        compact = re.sub(r"\s+", "", compact)
        if len(compact) >= 6:
            starts.setdefault(compact[:6], []).append(line_no)
    for start, line_numbers in starts.items():
        if len(line_numbers) < 3:
            continue
        line_no = line_numbers[0]
        findings.append(
            Finding(
                path=path_label,
                line=line_no,
                column=1,
                severity="low",
                category="structure-review",
                pattern_id="repeated-paragraph-start",
                match=start,
                count=len(line_numbers),
                excerpt=lines[line_no - 1].strip()[:56],
                advice=f"有 {len(line_numbers)} 段使用相同开头；结合段落主导任务判断是否机械复现。",
            )
        )

    for index in range(1, len(blocks)):
        previous_line, previous_text, previous_section = blocks[index - 1]
        line_no, text, section = blocks[index]
        if section != previous_section or min(len(previous_text), len(text)) < 60:
            continue
        previous_tokens = content_tokens(previous_text)
        tokens = content_tokens(text)
        if not previous_tokens or not tokens:
            continue
        shared = previous_tokens & tokens
        ratio = len(shared) / len(previous_tokens | tokens)
        if len(shared) >= 18 and ratio >= 0.42:
            findings.append(
                Finding(
                    path=path_label,
                    line=line_no,
                    column=1,
                    severity="medium",
                    category="structure-review",
                    pattern_id="adjacent-paragraph-overlap",
                    match=";".join(sorted(shared)[:6]),
                    count=1,
                    excerpt=lines[line_no - 1].strip()[:56],
                    advice=f"与约第 {previous_line} 行的上一段重合较高；核对是否重复解释同一论点或限制。",
                )
            )

    sentences: list[tuple[int, int]] = []
    for line_no, text, _ in blocks:
        for sentence in re.split(r"[。！？；]+", text):
            length = len(re.sub(r"\s+", "", sentence))
            if 12 <= length <= 120:
                sentences.append((line_no, length))
    for start in range(0, max(0, len(sentences) - 5)):
        window = sentences[start : start + 6]
        lengths = [length for _, length in window]
        mean = sum(lengths) / len(lengths)
        variance = sum((length - mean) ** 2 for length in lengths) / len(lengths)
        coefficient = math.sqrt(variance) / mean if mean else 1.0
        if 20 <= mean <= 80 and coefficient <= 0.08:
            line_no = window[0][0]
            findings.append(
                Finding(
                    path=path_label,
                    line=line_no,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="uniform-sentence-rhythm",
                    match=",".join(str(length) for length in lengths),
                    count=6,
                    excerpt=lines[line_no - 1].strip()[:56],
                    advice="连续六句长度高度接近；只在句法和段落任务也机械重复时调整节奏。",
                )
            )
            break
    return findings


SIGNIFICANCE_TAIL_RE = re.compile(
    r"为[^。！？；\n]{2,52}提供(?:了)?[^。！？；\n]{0,10}"
    r"(?:理论支撑|实践支撑|实证支撑|支撑|依据|基础|参考|借鉴|启示|条件)[。！？]?$"
)
MIN_SUBSTANTIVE_PARAGRAPH = 45
SIGNIFICANCE_WINDOW = 5
SIGNIFICANCE_CLUSTER_MIN = 3


def significance_tail_cluster_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
) -> list[Finding]:
    """Report windows where significance-support tails cluster as paragraph closers."""
    findings: list[Finding] = []
    window: list[tuple[int, str | None]] = []
    section = None
    for line_no, text, block_section in paragraph_blocks(visible, line_limit):
        if block_section != section:
            section = block_section
            window = []
        compact = re.sub(r"\s+", "", text)
        if len(compact) < MIN_SUBSTANTIVE_PARAGRAPH:
            continue
        tail = SIGNIFICANCE_TAIL_RE.search(text.rstrip())
        window.append((line_no, tail.group(0) if tail else None))
        if len(window) > SIGNIFICANCE_WINDOW:
            window.pop(0)
        hits = [(hit_line, hit_text) for hit_line, hit_text in window if hit_text]
        if len(hits) >= SIGNIFICANCE_CLUSTER_MIN:
            hit_line, hit_text = hits[-1]
            hit_lines = ", ".join(str(item[0]) for item in hits)
            findings.append(
                Finding(
                    path=path_label,
                    line=hit_line,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="significance-tail-cluster",
                    match=hit_text,
                    count=len(hits),
                    excerpt=lines[hit_line - 1].strip()[:56],
                    advice=(
                        f"近窗口 {len(window)} 个实质段中 {len(hits)} 段以同类意义支撑句尾收束"
                        f"（约第 {hit_lines} 行）；结合章节功能核对是否拔高或凑意义，"
                        "单次命中不构成问题。"
                    ),
                )
            )
            window = []
    return findings


EXTERNAL_NOTE_TITLES = (
    "待确认事项",
    "需确认事项",
    "待补充事项",
    "需补充信息",
    "待补充材料",
    "风险提醒",
    "核验提示",
    "写作说明",
    "材料缺口",
)
EXTERNAL_NOTE_PREFIX = re.compile(
    r"^(?:#{1,6}\s*|[一二三四五六七八九十]+、|\d+[.、．]|第[一二三四五六七八九十百\d]+[章节部分]|[（(][一二三四五六七八九十\d]+[)）])\s*"
)
EXTERNAL_NOTE_BOUNDARY = "：:，,。（()）【】 \t"


def unexpected_external_note_findings(
    path_label: str,
    visible: list[str],
    delivery_mode: str,
    line_limit: int,
) -> list[Finding]:
    """Flag production-note headings inside a final body delivered without them."""
    if delivery_mode not in ("body-only", "body-with-suggestions"):
        return []
    for line_index, line in enumerate(visible[:line_limit]):
        stripped = line.strip()
        if not stripped:
            continue
        remainder = EXTERNAL_NOTE_PREFIX.sub("", stripped, count=1).strip()
        remainder = re.sub(r"^[（(][一二三四五六七八九十\d]+[)）]\s*", "", remainder)
        for title in EXTERNAL_NOTE_TITLES:
            if not remainder.startswith(title):
                continue
            tail = remainder[len(title) :].strip()
            if tail and tail[0] not in EXTERNAL_NOTE_BOUNDARY:
                continue
            return [
                Finding(
                    path=path_label,
                    line=line_index + 1,
                    column=1,
                    severity="high",
                    category="production-residue",
                    pattern_id="unexpected-external-note",
                    match=stripped,
                    count=1,
                    excerpt=stripped[:56],
                    advice="只交付正文的终稿不应附带待确认、需补充、风险提醒等制作性说明；移出正文或并入正文后建议。",
                )
            ]
    return []


def unbalanced_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
) -> list[Finding]:
    findings: list[Finding] = []
    cleaned_lines = [ENGLISH_APOSTROPHE.sub("'", line) for line in visible[:line_limit]]
    text = "\n".join(cleaned_lines)
    pairs = (("“", "”"), ("‘", "’"), ("「", "」"), ("『", "』"), ("《", "》"), ("（", "）"), ("【", "】"), ("[", "]"))
    for opening, closing in pairs:
        opening_count = text.count(opening)
        closing_count = text.count(closing)
        if opening_count == closing_count:
            continue
        target = opening if opening_count > closing_count else closing
        line_index = next((index for index, line in enumerate(cleaned_lines) if target in line), 0)
        column = cleaned_lines[line_index].find(target) if cleaned_lines else 0
        findings.append(
            Finding(
                path=path_label,
                line=line_index + 1,
                column=max(0, column) + 1,
                severity="medium",
                category="punctuation",
                pattern_id="unbalanced-pair",
                match=f"{opening}{closing}",
                count=abs(opening_count - closing_count),
                excerpt=lines[line_index].strip()[:56] if lines else "",
                advice="检查成对符号是否缺失；引用、公式和模板中的特殊用法需人工确认。",
            )
        )
    return findings


def scan(
    path_label: str,
    text: str,
    *,
    include_format: bool = False,
    include_structure: bool = False,
    delivery_mode: str = "generic",
) -> list[Finding]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    masks = protected_masks(lines)
    visible = [visible_line(line, mask) for line, mask in zip(lines, masks)]
    line_limit = body_limit(lines, delivery_mode)
    findings: list[Finding] = []

    if delivery_mode != "review-only":
        add_pattern_findings(findings, path_label, lines, visible, SEMANTIC_PATTERNS, line_limit)
        findings.extend(vague_attribution_findings(path_label, lines, visible, line_limit))
        findings.extend(paired_skeleton_findings(path_label, lines, visible, line_limit))
        findings.extend(frequency_findings(path_label, lines, visible, line_limit))
    if delivery_mode in ("body-only", "body-with-suggestions"):
        add_pattern_findings(findings, path_label, lines, visible, FINAL_BODY_PATTERNS, line_limit)
        findings.extend(
            unexpected_external_note_findings(path_label, visible, delivery_mode, line_limit)
        )
    add_pattern_findings(findings, path_label, lines, visible, DELIVERY_PATTERNS, line_limit)
    if line_limit < len(lines):
        # Still guard against explicit AI-identity or thought-process leaks in suggestion appendices.
        suggestion_guard = tuple(p for p in DELIVERY_PATTERNS if p[2] in ("model-identity", "thought-process"))
        suggestion_findings: list[Finding] = []
        add_pattern_findings(
            suggestion_findings,
            path_label,
            lines[line_limit:],
            visible[line_limit:],
            suggestion_guard,
            len(lines) - line_limit,
        )
        for item in suggestion_findings:
            findings.append(
                Finding(
                    path=item.path,
                    line=item.line + line_limit,
                    column=item.column,
                    severity=item.severity,
                    category=item.category,
                    pattern_id=item.pattern_id,
                    match=item.match,
                    count=item.count,
                    excerpt=item.excerpt,
                    advice=item.advice,
                )
            )

    if include_format:
        add_pattern_findings(findings, path_label, lines, visible, FORMAT_PATTERNS, line_limit)
        findings.extend(unbalanced_findings(path_label, lines, visible, line_limit))
    if include_structure and delivery_mode != "review-only":
        findings.extend(structure_findings(path_label, lines, visible, line_limit))
        findings.extend(significance_tail_cluster_findings(path_label, lines, visible, line_limit))

    unique: list[Finding] = []
    seen: set[tuple[str, int, int, str, str]] = set()
    for finding in findings:
        key = (finding.path, finding.line, finding.column, finding.category, finding.match)
        if key in seen:
            continue
        seen.add(key)
        unique.append(finding)
    return unique


def print_text(findings: Iterable[Finding]) -> None:
    for finding in findings:
        print(
            f"{finding.path}:{finding.line}:{finding.column}: "
            f"{finding.severity}: {finding.pattern_id}: {finding.match}"
        )
        print(f"  {finding.excerpt} | {finding.advice}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="Report candidate language and residue risks in Chinese academic drafts."
    )
    parser.add_argument("files", nargs="+", help="Text/Markdown/DOCX files, or '-' for stdin.")
    parser.add_argument("--encoding", help="Encoding for plain-text inputs.")
    parser.add_argument("--json", action="store_true", help="Emit a JSON array of findings.")
    parser.add_argument("--format", action="store_true", help="Also report punctuation and format candidates.")
    parser.add_argument(
        "--structure",
        action="store_true",
        help="Also report repeated starts, overlap, uniform rhythm, and clustered significance tails.",
    )
    parser.add_argument(
        "--delivery-mode",
        choices=DELIVERY_MODES,
        default="generic",
        help="Select final-body, body-with-suggestions, or review-output handling.",
    )
    parser.add_argument("--strict", action="store_true", help="Return 1 when findings meet --fail-on; never rewrites.")
    parser.add_argument(
        "--fail-on",
        choices=("low", "medium", "high"),
        default="high",
        help="Severity threshold used only with --strict (default: high).",
    )
    args = parser.parse_args(argv)

    findings: list[Finding] = []
    had_read_error = False
    for file_arg in args.files:
        try:
            path_label, text = read_text(file_arg, args.encoding)
        except InputReadError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            had_read_error = True
            continue
        findings.extend(
            scan(
                path_label,
                text,
                include_format=args.format,
                include_structure=args.structure,
                delivery_mode=args.delivery_mode,
            )
        )

    if args.json:
        print(json.dumps([asdict(finding) for finding in findings], ensure_ascii=False, indent=2))
    elif findings:
        print_text(findings)
    elif not had_read_error:
        print("No candidate prose risks found.")

    if had_read_error:
        return 2
    if args.strict:
        threshold = SEVERITY_RANK[args.fail_on]
        return 1 if any(SEVERITY_RANK[finding.severity] >= threshold for finding in findings) else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
