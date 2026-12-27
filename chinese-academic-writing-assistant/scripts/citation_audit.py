#!/usr/bin/env python3
"""Read-only citation coverage and reference structure audit.

The scanner reports candidates. It never inserts, replaces, or rewrites a
citation. Semantic support, source authority, and institutional requirements
remain human/model review tasks after reading the cited source.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass

sys.dont_write_bytecode = True

from prose_lint import (
    InputReadError,
    POST_REFERENCE_HEADING,
    REFERENCE_HEADING,
    read_text,
)


NUMERIC_CITATION = re.compile(
    # Scan a numeric-shaped bracket once; validate its tokens separately.
    # Nested repetitions of optional separators can backtrack exponentially.
    r"\[(\d[\d\s,，;；–—-]*)\](?!\()"
)
NUMERIC_REFERENCE = re.compile(r"^\s*\[\s*(\d+)\s*\]\s*(.+?)\s*$")
GOV_DOC_YEAR_BRACKET = re.compile(r"[\u4e00-\u9fff]\[\s*(?:19|20)\d{2}\s*\]\s*\d*\s*号")
FENCE_LINE = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})(?P<info>[^\r\n]*)$")
INLINE_CODE = re.compile(r"`+[^`\n]*`+")
INLINE_MATH = re.compile(r"\$\$[^$\n]+\$\$|\$[^$\n]+\$|\\\([^\n]*?\\\)|\\\[[^\n]*?\\\]")
LATEX_NON_PROSE_ENV = re.compile(
    r"(?s)\\begin\{(?:verbatim|Verbatim|lstlisting|minted|comment|equation\*?|align\*?|gather\*?|math|displaymath)\}"
    r".*?\\end\{(?:verbatim|Verbatim|lstlisting|minted|comment|equation\*?|align\*?|gather\*?|math|displaymath)\}"
)

EN_SURNAME_PARTICLES = r"(?:(?:[Vv]an|[Vv]on|[Dd]e|[Dd]el|[Dd]ella|[Dd]er|[Ll]a|[Ll]e|[Dd]i|[Dd]a|[Ss]t\.?)\s+)*"
EN_AUTHOR = rf"{EN_SURNAME_PARTICLES}[A-Z][A-Za-z'’.-]*"
EN_ORG_AUTHOR = r"[A-Z][A-Za-z'’.-]*(?:\s+(?:of|for|and|the|on|in|[A-Z][A-Za-z'’.-]*)){1,5}"
CN_AUTHOR = r"[\u4e00-\u9fff]{2,24}(?:[·•][\u4e00-\u9fff]{1,12})*(?:等)?"
AUTHOR_TOKEN = (
    rf"(?:{EN_AUTHOR}(?:\s*,\s*{EN_AUTHOR})*(?:\s*,?\s*(?:&|and)\s*{EN_AUTHOR}|\s*,?\s*et\s+al\.?)?"
    rf"|{EN_ORG_AUTHOR}"
    rf"|{CN_AUTHOR}(?:\s*[、与和]\s*{CN_AUTHOR})*)"
)
NARRATIVE_AUTHOR_TOKEN = (
    rf"(?:{EN_AUTHOR}(?:\s+(?:&|and)\s+{EN_AUTHOR}|\s+et\s+al\.?)?"
    rf"|{CN_AUTHOR}(?:\s*[、与和]\s*{CN_AUTHOR})*)"
)
YEAR_TOKEN = r"(?:19|20)\d{2}[a-z]?"
YEAR_LIST = rf"{YEAR_TOKEN}(?:\s*[,，、]\s*{YEAR_TOKEN})*"
PARENTHETICAL_AUTHOR_YEAR = re.compile(
    rf"[（(]\s*{AUTHOR_TOKEN}\s*[,，]\s*{YEAR_LIST}"
    rf"(?:\s*[;；]\s*{AUTHOR_TOKEN}\s*[,，]\s*{YEAR_LIST})*\s*[）)]"
)
NARRATIVE_AUTHOR_YEAR = re.compile(
    rf"(?P<author>{NARRATIVE_AUTHOR_TOKEN})\s*[（(]\s*(?P<years>{YEAR_LIST})\s*[）)]"
)
GENERIC_NARRATIVE_AUTHORS = {
    "本研究",
    "该研究",
    "已有研究",
    "相关研究",
    "国内研究",
    "国外研究",
    "研究结果",
    "调查结果",
    "项目报告",
    "本项目",
    "该项目",
    "本课题",
    "该课题",
    "调查阶段",
}
GENERIC_NARRATIVE_AUTHOR = re.compile(
    r"^(?:(?:本|该|此)?(?:研究|项目|课题|调查|报告)(?:阶段|期间|期内)?|"
    r"(?:本|该|此)?(?:阶段|期间|期内|年度|年份|学期))$"
)
GENERIC_NARRATIVE_PERIOD_SUFFIXES = (
    "阶段", "期间", "期内", "年度", "年份", "学期",
    "规划", "纲要", "条例", "办法", "意见", "通知", "决定", "方案", "指南", "标准", "规范",
    "法律", "法规", "宪章", "公约", "宣言", "白皮书", "蓝皮书", "年鉴", "公报", "普查",
    "疫情", "冲击", "危机", "改革", "试点", "政策", "工程", "行动", "计划", "战争", "事件",
)
LATEX_CITATION = re.compile(r"\\cite\w*\{[^{}\n]+\}")
FOOTNOTE_CITATION = re.compile(
    r"(?:(?<=\S)\[\^(?:en)?\d+\]|\[\^(?:en)?\d+\](?!\s*[:：]))"
    r"|(?<=[\u4e00-\u9fffA-Za-z0-9）》」”])[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳](?=[。！？，；,;.!?）)\s]|$)"
    r"|\\footnote\{[^{}\n]*\}"
)
FOOTNOTE_DEFINITION_LINE = re.compile(r"^\s*\[\^(?:en)?\d+\]\s*[:：]")
SECONDARY_LEAD_PREFIX = re.compile(
    r"^(?:转引自|引自|参见|详见|cited\s+in|see(?:\s+also)?|cf\.?)\s*",
    re.IGNORECASE,
)
SECONDARY_PAGE_SUFFIX = (
    r"(?:\s*[,，:：]\s*(?:pp?\.?\s*\d+(?:\s*[-–—]\s*\d+)?|第?\s*\d+(?:\s*[-–—]\s*\d+)?\s*页|\d+(?:\s*[-–—]\s*\d+)?))?"
)
SECONDARY_NARRATIVE_AY = re.compile(
    rf"(?P<orig_author>{NARRATIVE_AUTHOR_TOKEN})\s*[（(]\s*(?P<orig_years>{YEAR_LIST})\s*[,，;；]\s*"
    rf"(?:转引自|引自|cited\s+in)\s*(?P<sec_author>{AUTHOR_TOKEN})\s*[,，]\s*(?P<sec_years>{YEAR_LIST}){SECONDARY_PAGE_SUFFIX}\s*[）)]",
    re.IGNORECASE,
)
SECONDARY_PAREN_COMBINED_AY = re.compile(
    rf"[（(]\s*(?P<orig_author>{AUTHOR_TOKEN})\s*[,，]\s*(?P<orig_years>{YEAR_LIST})\s*[,，;；]\s*"
    rf"(?:转引自|引自|cited\s+in)\s*(?P<sec_author>{AUTHOR_TOKEN})\s*[,，]\s*(?P<sec_years>{YEAR_LIST}){SECONDARY_PAGE_SUFFIX}\s*[）)]",
    re.IGNORECASE,
)
SECONDARY_PAREN_STANDALONE_AY = re.compile(
    rf"[（(]\s*(?:转引自|引自|cited\s+in)\s*(?P<sec_author>{AUTHOR_TOKEN})\s*[,，]\s*(?P<sec_years>{YEAR_LIST}){SECONDARY_PAGE_SUFFIX}\s*[）)]",
    re.IGNORECASE,
)
SECONDARY_PAREN_NUMERIC = re.compile(
    r"[（(]\s*(?:转引自|引自|cited\s+in)[^）)\n]{0,36}\[\d[\d\s,，;；–—-]*\]\s*[）)]",
    re.IGNORECASE,
)
DOI = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)
SENTENCE = re.compile(r"[^。！？!?；;]+[。！？!?；;]?", re.MULTILINE)
OWN_STUDY = re.compile(
    r"^\s*(?:(?:本研究|本文|本项目|本节|本章|笔者|我们)(?:的|在|通过|采用|发现|结果|认为|提出|分析|考察|讨论|设计|实现|构建|拟|计划|预计)?"
    r"|(?:表|图)\s*\d+(?:[-.]\d+)?[^\n。！？；;]{0,16}(?:表明|显示|说明|可知|可见|呈现)"
    r"|(?:基准|模型|实证|上述|前文)?(?:回归|估计|检验|实验|测试|仿真|调查|访谈|统计|计算|对比)(?:结果|分析|数据)(?:表明|显示|说明|可知|可见|发现))"
)
PROPOSAL_PLAN = re.compile(
    r"(?:本研究|本文|本课题|项目|笔者|我们)?(?:拟(?:采用|开展|构建|设计|通过|选取|访谈|收集|分析)|计划(?:于|在|采用|开展|完成)|预计(?:完成|形成|产出))"
)
EXTERNAL_ATTRIBUTION = re.compile(
    r"(?:已有|既有|相关|国内外)?(?:研究|文献|学者|报告|调查|标准|规范|政策|指南|统计)(?:表明|显示|指出|认为|发现|证实|规定|要求|提出)|"
    r"(?:根据|依据|按照)[^。！？!?；;]{0,24}(?:研究|报告|调查|标准|规范|政策|指南|统计)"
)
HIGH_RISK = re.compile(
    r"(?:(?<!\d)\d+(?:\.\d+)?\s*(?:%|％|倍|万|亿|人|项|篇|年|个月|天)|"
    r"导致|造成|促使|促进|提高|提升|降低|减少|优于|高于|低于|显著|相关性|因果|"
    r"首次|填补[^。！？!?；;]{0,12}空白|尚无研究|缺乏研究|普遍认为|一致认为)"
)
GENERAL_CLAIM = re.compile(
    r"(?:表明|显示|说明|证实|发现|指出|认为|提出|通常|往往|普遍|主要|核心|关键|有助于|影响|"
    r"可分为|是指|定义为|包括|集中于|呈现|形成|构成)"
)
LOWERCASE_PARTICLE_LEAD = re.compile(
    r"^(?:(?:van|von|de|del|della|der|la|le|di|da|st\.?)\s+)+[A-Z]"
)
BIB_TYPE_BRACKET = re.compile(r"[\[［][A-Z]{1,3}(?:/[A-Z]{2})?[\]］]")
NON_AUTHOR_REF_SUFFIXES = (
    "学报", "杂志", "期刊", "出版社", "大学", "学院", "社会科学版）", "自然科学版）", "哲学社会科学版）",
    "Publishers", "Publisher", "Press", "University", "Journal", "Review", "Transactions", "Proceedings",
)
PLAUSIBLE_AUTHOR_START = re.compile(
    r"^(?:[A-Z]|[\u4e00-\u9fff]|(?:(?:van|von|de|del|della|der|la|le|di|da|st\.?)\s+)+[A-Z])"
)


@dataclass(frozen=True)
class Finding:
    line: int
    severity: str
    category: str
    code: str
    detail: str
    excerpt: str


def _mask_preserving_newlines(text: str, pattern: re.Pattern[str]) -> str:
    return pattern.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def mask_body_non_prose(text: str) -> str:
    output: list[str] = []
    marker = ""
    minimum_length = 0
    for line in text.splitlines(keepends=True):
        match = FENCE_LINE.fullmatch(line.rstrip("\r\n"))
        if marker:
            output.append(re.sub(r"[^\r\n]", " ", line))
            if (
                match
                and match["fence"][0] == marker
                and len(match["fence"]) >= minimum_length
                and not match["info"].strip(" \t")
            ):
                marker = ""
            continue
        if match and (match["fence"][0] == "~" or "`" not in match["info"]):
            marker = match["fence"][0]
            minimum_length = len(match["fence"])
            output.append(re.sub(r"[^\r\n]", " ", line))
        else:
            output.append(line)
    masked = "".join(output)
    for pattern in (LATEX_NON_PROSE_ENV, INLINE_CODE, INLINE_MATH, GOV_DOC_YEAR_BRACKET):
        masked = _mask_preserving_newlines(masked, pattern)
    return masked


def split_document(text: str) -> tuple[str, str, int | None]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for index, line in enumerate(lines):
        if REFERENCE_HEADING.match(line):
            end_index = len(lines)
            for post_idx in range(index + 1, len(lines)):
                if POST_REFERENCE_HEADING.match(lines[post_idx]):
                    end_index = post_idx
                    break
            return "\n".join(lines[:index]), "\n".join(lines[index + 1 : end_index]), index + 1
    return "\n".join(lines), "", None


def parse_numeric_group(group: str) -> tuple[list[int], list[str]]:
    result: list[int] = []
    unparsed: list[str] = []
    parts = re.split(r"[,，;；]", group)
    for index, part in enumerate(parts):
        token = part.strip()
        if not token:
            if index != len(parts) - 1:
                unparsed.append("存在空编号项")
            continue
        range_match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", token)
        if range_match:
            try:
                start, end = (int(value) for value in range_match.groups())
            except ValueError:
                unparsed.append(f"{token[:60]} 的数值无法转换")
                continue
            if start > end:
                unparsed.append(f"{token[:60]} 的范围起点大于终点")
            elif end - start > 200:
                # This is an expansion budget, not a maximum reference ID.
                unparsed.append(f"{token[:60]} 超出单个范围的展开预算")
            else:
                result.extend(range(start, end + 1))
            continue
        if token.isdigit():
            try:
                result.append(int(token))
            except ValueError:
                unparsed.append(f"{token[:60]} 的数值无法转换")
        else:
            unparsed.append(f"{token[:60]} 不是可解析的编号或范围")
    return result, unparsed


def expand_numeric_group(group: str) -> list[int]:
    return parse_numeric_group(group)[0]


def numeric_citations(text: str) -> list[int]:
    return audit_numeric_citations(text)[0]


def audit_numeric_citations(text: str) -> tuple[list[int], list[Finding], list[tuple[int, int, str]]]:
    masked = mask_body_non_prose(text)
    values: list[int] = []
    findings: list[Finding] = []
    first_appearances: list[tuple[int, int, str]] = []
    seen_ids: set[int] = set()
    line_no = 1
    previous_end = 0
    for match in NUMERIC_CITATION.finditer(masked):
        line_no += masked.count("\n", previous_end, match.start())
        inner = match.group(1).strip()
        # Zero-based array indices ([0], Door[0]), closed intervals ([0, 1]), and 4-digit years ([2025]) are not 1-based references.
        if re.match(r"^0(?:\D|$)", inner) or re.fullmatch(r"(?:19|20)\d{2}", inner):
            line_no += masked.count("\n", match.start(), match.end())
            previous_end = match.end()
            continue
        parsed, unparsed = parse_numeric_group(inner)
        for num in parsed:
            if num not in seen_ids:
                seen_ids.add(num)
                first_appearances.append((num, line_no, text[match.start() : match.end()][:100]))
        values.extend(parsed)
        if unparsed:
            findings.append(
                Finding(
                    line_no,
                    "high",
                    "citation-structure",
                    "unparsed-numeric-citation",
                    "编号引文未能完整解析：" + "；".join(unparsed),
                    text[match.start() : match.end()][:100],
                )
            )
        line_no += masked.count("\n", match.start(), match.end())
        previous_end = match.end()
    return values, findings, first_appearances


def narrative_author_year_matches(text: str) -> list[re.Match[str]]:
    return [
        match
        for match in NARRATIVE_AUTHOR_YEAR.finditer(text)
        if not is_generic_narrative_author(
            strip_cn_narrative_prefix(
                match.group("author"),
                after_close_paren=(match.start() > 0 and text[match.start() - 1] in "）)"),
            )
        )
    ]


def is_generic_narrative_author(author: str) -> bool:
    cleaned = author.strip()
    return (
        cleaned in GENERIC_NARRATIVE_AUTHORS
        or cleaned.lower() in ("gs", "审图号")
        or cleaned.endswith(("法院", "检察院", "仲裁委员会"))
        or bool(GENERIC_NARRATIVE_AUTHOR.fullmatch(cleaned))
        or cleaned.endswith(GENERIC_NARRATIVE_PERIOD_SUFFIXES)
    )


def has_author_year_citation(text: str) -> bool:
    return bool(
        PARENTHETICAL_AUTHOR_YEAR.search(text)
        or narrative_author_year_matches(text)
        or SECONDARY_NARRATIVE_AY.search(text)
        or SECONDARY_PAREN_COMBINED_AY.search(text)
        or SECONDARY_PAREN_STANDALONE_AY.search(text)
    )


AUTHOR_YEAR_SINGLE = re.compile(
    rf"^\s*(?P<author>{AUTHOR_TOKEN})\s*[,，]\s*(?P<years>{YEAR_LIST})\s*$"
)
AUTHOR_YEAR_YEAR_CAPTURE = re.compile(rf"({YEAR_TOKEN})")
REFERENCE_AUTHOR_THEN_PAREN_YEAR = re.compile(
    r"^(?P<authors>(?:(?![.。]\s*(?:[\u4e00-\u9fff]{2,}|[A-Z][a-z]{2,}\s+[a-z]))[^（(\n]){1,160}?)\s*"
    rf"[（(]\s*(?P<year>{YEAR_TOKEN})\s*[）)]\s*[.。]?"
)
REFERENCE_AUTHOR_THEN_PLAIN_YEAR = re.compile(
    r"^(?P<authors>(?:(?![.。]\s*(?:[\u4e00-\u9fff]{2,}|[A-Z][a-z]{2,}\s+[a-z]))[^(\n]){1,160}?)"
    rf"[,，.]\s*(?P<year>{YEAR_TOKEN})\s*[.,，:：]"
)
REFERENCE_POST_TITLE_YEAR = re.compile(
    rf"[.。]\s*(?P<year>{YEAR_TOKEN})\s*[.,，:：]"
)
REFERENCE_LEADING_AUTHORS = re.compile(
    rf"^(?P<authors>{EN_AUTHOR}(?:\s*,\s*(?:[A-Z]\.(?:\s*[A-Z]\.)*|{EN_AUTHOR}))*(?:\s*(?:[,，]|&|and)\s*(?:[A-Z]\.\s*)*{EN_AUTHOR}(?:\s*,\s*[A-Z]\.(?:\s*[A-Z]\.)*)?)*(?:\s+et\s+al\.?)?"
    rf"|{CN_AUTHOR}(?:\s*[,，、与和]\s*{CN_AUTHOR})*(?:\s*等)?)"
)


def _split_author_parts(cleaned: str) -> list[str]:
    parts: list[str] = []
    for chunk in re.split(r"\s+(?:&|and)\s+|[,，、]", cleaned):
        token = chunk.strip()
        if not token:
            continue
        m_pair = re.fullmatch(r"([\u4e00-\u9fff]{2,4})\s*[与和]\s*([\u4e00-\u9fff]{2,4}(?:等)?)", token)
        if m_pair and not token.startswith("中华人民共"):
            parts.extend([m_pair.group(1), m_pair.group(2)])
        else:
            parts.append(token)
    return parts


def normalize_author_key(raw: str) -> str:
    cleaned = SECONDARY_LEAD_PREFIX.sub("", re.sub(r"\s+", " ", raw.strip())).rstrip(".。")
    parts = _split_author_parts(cleaned)
    first = (parts[0] if parts else cleaned).rstrip(".。")
    first = SECONDARY_LEAD_PREFIX.sub("", first)
    first = re.sub(r"(?:等|et\s+al\.?)$", "", first, flags=re.IGNORECASE).strip().rstrip(".。")
    if re.search(r"[\u4e00-\u9fff]", first):
        return re.sub(r"\s+", "", first).replace("•", "·")
    return re.sub(r"\s+", " ", first).lower()


def normalize_author_signature(raw: str) -> tuple[str, ...]:
    cleaned = re.sub(r"\s+", " ", raw.strip()).rstrip(".。")
    cleaned = re.sub(r"(?:等|et\s+al\.?)$", "", cleaned, flags=re.IGNORECASE).strip().rstrip(".。")
    parts = _split_author_parts(cleaned)
    tokens: list[str] = []
    for part in parts:
        token = part.strip().rstrip(".。")
        if not token:
            continue
        if re.fullmatch(r"(?:[A-Z]\.?)+", re.sub(r"\s+", "", token)):
            continue
        if re.search(r"[\u4e00-\u9fff]", token):
            tokens.append(re.sub(r"\s+", "", token).replace("•", "·"))
        else:
            tokens.append(re.sub(r"\s+", " ", token).lower())
    return tuple(tokens)


def _is_plausible_reference_author(raw: str) -> bool:
    stripped = raw.strip()
    if not stripped or not PLAUSIBLE_AUTHOR_START.match(stripped):
        return False
    if BIB_TYPE_BRACKET.search(stripped) or "http://" in stripped.lower() or "https://" in stripped.lower() or "/" in stripped:
        return False
    if stripped.endswith(NON_AUTHOR_REF_SUFFIXES):
        return False
    if re.search(r"[\u4e00-\u9fff]", stripped):
        key = normalize_author_key(stripped)
        if len(key) < 2 or len(key) > 24 or is_generic_narrative_author(key):
            return False
    return True


CN_NARRATIVE_PREFIX = re.compile(
    r"^(?:此外|另外|同时|以及|还有|其中|而且|但是|然而|不过|并且|可见|表明|指出|认为|显示|证实|得到|得到了|"
    r"根据|依据|按照|参照|参考|基于|结合|正如|至于|关于|对于|针对|由|据|从|在|向|对|和|与|及)+"
)


def strip_cn_narrative_prefix(author: str, *, after_close_paren: bool = False) -> str:
    cleaned = author.strip()
    if after_close_paren:
        cleaned = re.sub(r"^(?:和|与|及|以及|还有|、)+", "", cleaned).strip()
    candidate = CN_NARRATIVE_PREFIX.sub("", cleaned).strip()
    if len(candidate) >= 2:
        return candidate
    return cleaned


def _sentence_bounds_at(text: str, pos: int) -> tuple[int, int]:
    seps = ("。", "！", "？", "；", ";", "\n")
    left = max((text.rfind(sep, 0, pos) for sep in seps), default=-1)
    right_candidates = [idx for sep in seps if (idx := text.find(sep, pos)) != -1]
    right = min(right_candidates) if right_candidates else len(text)
    return left + 1, right


def extract_author_year_citations_with_secondary(
    text: str,
) -> tuple[list[tuple[int, str, str, str]], dict[tuple[str, str], tuple[int, str]]]:
    masked = mask_body_non_prose(text)
    citations: list[tuple[int, str, str, str]] = []
    secondary_originals: dict[tuple[str, str], tuple[int, str]] = {}
    consumed_spans: list[tuple[int, int]] = []
    standalone_sec_sentences: list[tuple[int, int, int]] = []

    def overlaps_consumed(start: int, end: int) -> bool:
        return any(start < c_end and end > c_start for c_start, c_end in consumed_spans)

    for pattern, is_narrative in (
        (SECONDARY_NARRATIVE_AY, True),
        (SECONDARY_PAREN_COMBINED_AY, False),
    ):
        for match in pattern.finditer(masked):
            if overlaps_consumed(match.start(), match.end()):
                continue
            consumed_spans.append((match.start(), match.end()))
            line_no = masked.count("\n", 0, match.start()) + 1
            raw_orig = match.group("orig_author")
            if is_narrative:
                after_close = match.start() > 0 and masked[match.start() - 1] in "）)"
                raw_orig = strip_cn_narrative_prefix(raw_orig, after_close_paren=after_close)
            orig_key = normalize_author_key(raw_orig)
            sec_key = normalize_author_key(match.group("sec_author"))
            display = re.sub(r"\s+", " ", match.group(0)).strip()
            if orig_key:
                for ym in AUTHOR_YEAR_YEAR_CAPTURE.finditer(match.group("orig_years")):
                    secondary_originals.setdefault((orig_key, ym.group(1).lower()), (line_no, display))
            if sec_key:
                for ym in AUTHOR_YEAR_YEAR_CAPTURE.finditer(match.group("sec_years")):
                    citations.append((line_no, sec_key, ym.group(1).lower(), display))

    for match in SECONDARY_PAREN_STANDALONE_AY.finditer(masked):
        if overlaps_consumed(match.start(), match.end()):
            continue
        consumed_spans.append((match.start(), match.end()))
        line_no = masked.count("\n", 0, match.start()) + 1
        sec_key = normalize_author_key(match.group("sec_author"))
        display = re.sub(r"\s+", " ", match.group(0)).strip()
        if sec_key:
            for ym in AUTHOR_YEAR_YEAR_CAPTURE.finditer(match.group("sec_years")):
                citations.append((line_no, sec_key, ym.group(1).lower(), display))
        s_start, _ = _sentence_bounds_at(masked, match.start())
        standalone_sec_sentences.append((s_start, match.start(), line_no))

    for match in SECONDARY_PAREN_NUMERIC.finditer(masked):
        s_start, _ = _sentence_bounds_at(masked, match.start())
        line_no = masked.count("\n", 0, match.start()) + 1
        standalone_sec_sentences.append((s_start, match.start(), line_no))

    for match in PARENTHETICAL_AUTHOR_YEAR.finditer(masked):
        if overlaps_consumed(match.start(), match.end()):
            continue
        line_no = masked.count("\n", 0, match.start()) + 1
        inner = re.sub(r"\s+", " ", match.group(0)[1:-1]).strip()
        for part in re.split(r"[;；]", inner):
            single = AUTHOR_YEAR_SINGLE.match(part)
            if not single:
                continue
            author_key = normalize_author_key(single.group("author"))
            if not author_key:
                continue
            for y_match in AUTHOR_YEAR_YEAR_CAPTURE.finditer(single.group("years")):
                citations.append((line_no, author_key, y_match.group(1).lower(), part.strip()))

    for match in narrative_author_year_matches(masked):
        if overlaps_consumed(match.start(), match.end()):
            continue
        line_no = masked.count("\n", 0, match.start()) + 1
        raw_author = match.group("author")
        after_close = match.start() > 0 and masked[match.start() - 1] in "）)"
        author_key = normalize_author_key(strip_cn_narrative_prefix(raw_author, after_close_paren=after_close))
        if not author_key:
            continue
        display = re.sub(r"\s+", " ", match.group(0)).strip()
        is_preceding_secondary = any(
            s_start <= match.start() < sec_pos for s_start, sec_pos, _ in standalone_sec_sentences
        )
        for y_match in AUTHOR_YEAR_YEAR_CAPTURE.finditer(match.group("years")):
            yr = y_match.group(1).lower()
            if is_preceding_secondary:
                secondary_originals.setdefault((author_key, yr), (line_no, display))
            else:
                citations.append((line_no, author_key, yr, display))
    return citations, secondary_originals


def extract_author_year_citations(text: str) -> list[tuple[int, str, str, str]]:
    return extract_author_year_citations_with_secondary(text)[0]


def _check_duplicate_dois(entries: list[tuple[str, int, str]]) -> list[Finding]:
    findings: list[Finding] = []
    doi_rows: dict[str, list[tuple[str, int]]] = {}
    for label, line_no, content in entries:
        for match in DOI.finditer(content):
            doi = match.group(0).rstrip(".,;:，。；：)]}>").lower()
            doi_rows.setdefault(doi, []).append((label, line_no))
    for doi, rows in doi_rows.items():
        if len(rows) > 1:
            identifiers = ", ".join(label for label, _ in rows)
            findings.append(
                Finding(
                    rows[0][1],
                    "high",
                    "reference-structure",
                    "duplicate-doi",
                    f"DOI {doi} 出现在 {identifiers}",
                    doi,
                )
            )
    return findings


def author_year_reference_entries(
    text: str, heading_line: int | None
) -> tuple[dict[tuple[str, str], list[tuple[int, str]]], list[Finding], list[tuple[str, int, str]]]:
    entries: dict[tuple[str, str], list[tuple[int, str]]] = {}
    signatures: dict[tuple[str, str], list[tuple[str, ...]]] = {}
    findings: list[Finding] = []
    offset = heading_line or 0
    doi_candidates: list[tuple[str, int, str]] = []
    raw_lines = text.splitlines()
    # Join multi-line APA/GB author lists where a line ends with ',' or '&' and the next line continues authors + (Year)
    merged_lines: list[tuple[int, str]] = []
    idx = 0
    while idx < len(raw_lines):
        line_no = offset + idx + 1
        cur = raw_lines[idx].strip()
        if (
            cur
            and not cur.startswith("#")
            and not NUMERIC_REFERENCE.match(cur)
            and PLAUSIBLE_AUTHOR_START.match(cur)
            and not AUTHOR_YEAR_YEAR_CAPTURE.search(cur)
            and cur.endswith((",", "，", "&", "and"))
        ):
            look = idx + 1
            acc = cur
            while look < min(len(raw_lines), idx + 5):
                nxt = raw_lines[look].strip()
                if not nxt or NUMERIC_REFERENCE.match(nxt) or nxt.startswith("#"):
                    break
                acc = acc + " " + nxt
                look += 1
                if AUTHOR_YEAR_YEAR_CAPTURE.search(nxt):
                    break
            merged_lines.append((line_no, acc))
            idx = look
            continue
        merged_lines.append((line_no, cur))
        idx += 1

    in_numeric_continuation = False
    for index, stripped in merged_lines:
        if not stripped:
            in_numeric_continuation = False
            continue
        if stripped.startswith("#"):
            in_numeric_continuation = False
            continue
        if NUMERIC_REFERENCE.match(stripped):
            in_numeric_continuation = not stripped.endswith((".", "。"))
            continue
        if in_numeric_continuation:
            in_numeric_continuation = not stripped.endswith((".", "。"))
            continue
        author_raw = ""
        year = ""
        m_paren = REFERENCE_AUTHOR_THEN_PAREN_YEAR.match(stripped)
        m_plain = REFERENCE_AUTHOR_THEN_PLAIN_YEAR.match(stripped)
        if m_paren:
            author_raw = m_paren.group("authors")
            year = m_paren.group("year").lower()
        elif m_plain:
            author_raw = m_plain.group("authors")
            year = m_plain.group("year").lower()
        else:
            lead = REFERENCE_LEADING_AUTHORS.match(stripped)
            post_year = REFERENCE_POST_TITLE_YEAR.search(stripped[lead.end() :] if lead else stripped)
            if lead and post_year:
                author_raw = lead.group("authors")
                year = post_year.group("year").lower()
        if not author_raw or not year or not _is_plausible_reference_author(author_raw):
            continue
        author_key = normalize_author_key(author_raw)
        if not author_key:
            continue
        sig = normalize_author_signature(author_raw)
        key = (author_key, year)
        existing_sigs = signatures.setdefault(key, [])
        if sig in existing_sigs:
            findings.append(
                Finding(
                    index,
                    "high",
                    "reference-structure",
                    "duplicate-author-year-reference",
                    f"著者—出版年条目 ({author_key}, {year}) 重复",
                    stripped[:100],
                )
            )
            continue
        if existing_sigs:
            findings.append(
                Finding(
                    index,
                    "medium",
                    "reference-structure",
                    "ambiguous-author-year-reference",
                    f"著者—出版年条目 ({author_key}, {year}) 存在同姓同年不同合著者，请核对正文区分",
                    stripped[:100],
                )
            )
        existing_sigs.append(sig)
        entries.setdefault(key, []).append((index, stripped))
        doi_candidates.append((f"{author_key} ({year})", index, stripped))
    return entries, findings, doi_candidates


def strip_author_year_citations(text: str) -> str:
    stripped = SECONDARY_PAREN_COMBINED_AY.sub("", text)
    stripped = SECONDARY_PAREN_STANDALONE_AY.sub("", stripped)
    stripped = SECONDARY_NARRATIVE_AY.sub(lambda m: m.group("orig_author"), stripped)
    stripped = PARENTHETICAL_AUTHOR_YEAR.sub("", stripped)

    def keep_author(match: re.Match[str]) -> str:
        raw_author = match.group("author")
        after_close = match.start() > 0 and stripped[match.start() - 1] in "）)"
        if not is_generic_narrative_author(strip_cn_narrative_prefix(raw_author, after_close_paren=after_close)):
            return raw_author
        return match.group(0)

    return NARRATIVE_AUTHOR_YEAR.sub(keep_author, stripped)


def has_citation_marker(text: str) -> bool:
    masked = mask_body_non_prose(text)
    if any(
        not re.match(r"^0(?:\D|$)", m.group(1).strip())
        for m in NUMERIC_CITATION.finditer(masked)
    ):
        return True
    return bool(
        has_author_year_citation(masked)
        or LATEX_CITATION.search(masked)
        or FOOTNOTE_CITATION.search(masked)
    )


def citation_schemes(text: str) -> set[str]:
    masked = mask_body_non_prose(text)
    schemes: set[str] = set()
    if any(
        not re.match(r"^0(?:\D|$)", m.group(1).strip())
        for m in NUMERIC_CITATION.finditer(masked)
    ):
        schemes.add("numeric")
    if has_author_year_citation(masked):
        schemes.add("author-year")
    if LATEX_CITATION.search(masked):
        schemes.add("latex")
    if FOOTNOTE_CITATION.search(masked):
        schemes.add("footnote")
    return schemes


def reference_entries(text: str, heading_line: int | None) -> tuple[dict[int, tuple[int, str]], list[Finding]]:
    entries: dict[int, tuple[int, str]] = {}
    findings: list[Finding] = []
    offset = heading_line or 0
    current_id: int | None = None
    for index, line in enumerate(text.splitlines(), start=offset + 1):
        stripped = line.strip()
        if not stripped:
            current_id = None
            continue
        match = NUMERIC_REFERENCE.match(line)
        if match:
            identifier = int(match.group(1))
            if identifier in entries:
                findings.append(
                    Finding(
                        index,
                        "high",
                        "reference-structure",
                        "duplicate-reference-id",
                        f"参考文献编号 [{identifier}] 重复",
                        stripped[:100],
                    )
                )
                current_id = None
                continue
            entries[identifier] = (index, match.group(2))
            current_id = identifier if not stripped.endswith((".", "。")) else None
            continue
        if current_id is not None:
            if not _is_plausible_reference_author(stripped) or not (
                REFERENCE_AUTHOR_THEN_PAREN_YEAR.match(stripped)
                or REFERENCE_AUTHOR_THEN_PLAIN_YEAR.match(stripped)
            ):
                prev_line, prev_content = entries[current_id]
                entries[current_id] = (prev_line, prev_content + " " + stripped)
                if stripped.endswith((".", "。")):
                    current_id = None
            else:
                current_id = None

    doi_rows: dict[str, list[tuple[int, int]]] = {}
    for identifier, (line_no, content) in entries.items():
        for match in DOI.finditer(content):
            doi = match.group(0).rstrip(".,;:，。；：)]}>").lower()
            doi_rows.setdefault(doi, []).append((identifier, line_no))
    for doi, rows in doi_rows.items():
        if len(rows) > 1:
            identifiers = ", ".join(f"[{identifier}]" for identifier, _ in rows)
            findings.append(
                Finding(
                    rows[0][1],
                    "high",
                    "reference-structure",
                    "duplicate-doi",
                    f"DOI {doi} 出现在 {identifiers}",
                    doi,
                )
            )
    return entries, findings


BLOCK_BOUNDARY = re.compile(
    r"^\s*(?:#{1,6}\s+|\||[-*+•]\s+|\d+[.)、]\s+|\d+(?:\.\d+){1,3}\s+\S"
    r"|第[一二三四五六七八九十百\d]+[章节部分]\s*|[一二三四五六七八九十]+、|[（(][一二三四五六七八九十\d]+[)）])"
)


def sentence_rows(body: str) -> list[tuple[int, str]]:
    masked = mask_body_non_prose(body)
    rows: list[tuple[int, str]] = []
    raw_lines = body.splitlines()
    masked_lines = masked.splitlines()

    block_raw: list[str] = []
    block_line_nos: list[int] = []

    def flush_block() -> None:
        if not block_raw:
            return
        joined_raw = "\n".join(block_raw)
        joined_masked = mask_body_non_prose(joined_raw)
        boundaries = list(joined_masked)
        for pattern in (
            NUMERIC_CITATION,
            SECONDARY_PAREN_COMBINED_AY,
            SECONDARY_PAREN_STANDALONE_AY,
            SECONDARY_NARRATIVE_AY,
            PARENTHETICAL_AUTHOR_YEAR,
            LATEX_CITATION,
            FOOTNOTE_CITATION,
        ):
            for citation in pattern.finditer(joined_masked):
                boundaries[citation.start() : citation.end()] = "x" * len(citation.group(0))
        for match in SENTENCE.finditer("".join(boundaries)):
            raw_sentence = joined_raw[match.start() : match.end()].strip()
            if len(re.sub(r"\s+", "", raw_sentence)) >= 8:
                newline_offset = joined_raw.count("\n", 0, match.start())
                line_no = block_line_nos[min(newline_offset, len(block_line_nos) - 1)]
                rows.append((line_no, re.sub(r"\s*\n\s*", " ", raw_sentence)))
        block_raw.clear()
        block_line_nos.clear()

    for line_no, (raw_line, m_line) in enumerate(zip(raw_lines, masked_lines), start=1):
        stripped = m_line.strip()
        raw_stripped = raw_line.strip()
        if (
            not stripped
            or raw_stripped.startswith("#")
            or raw_stripped.startswith("|")
            or FOOTNOTE_DEFINITION_LINE.match(raw_stripped)
        ):
            flush_block()
            continue
        if BLOCK_BOUNDARY.match(raw_stripped):
            flush_block()
        block_raw.append(raw_line)
        block_line_nos.append(line_no)
        if stripped.endswith(("。", "！", "？", "!", "?", "；", ";")):
            flush_block()
    flush_block()
    return rows


def is_claim_candidate(sentence: str, mode: str) -> bool:
    visible = FOOTNOTE_CITATION.sub(
        "",
        NUMERIC_CITATION.sub("", LATEX_CITATION.sub("", mask_body_non_prose(sentence))),
    )
    visible = strip_author_year_citations(visible).strip()
    if OWN_STUDY.match(visible) and not EXTERNAL_ATTRIBUTION.search(visible):
        return False
    if mode == "proposal" and PROPOSAL_PLAN.search(visible) and not EXTERNAL_ATTRIBUTION.search(visible):
        return False
    if EXTERNAL_ATTRIBUTION.search(visible) or HIGH_RISK.search(visible):
        return True
    if mode == "literature-review" and GENERAL_CLAIM.search(visible):
        return True
    return bool(has_citation_marker(sentence) and GENERAL_CLAIM.search(visible))


def _resolve_chinese_ay_key(
    author_key: str,
    year: str,
    ay_entries: dict[tuple[str, str], list[tuple[int, str]]],
) -> tuple[str, str]:
    direct = (author_key, year)
    if direct in ay_entries or not re.search(r"[\u4e00-\u9fff]", author_key):
        return direct
    # 1. Narrative prefix remainder: body had extra prefix before the bibliography author name
    suffix_matches = [
        ek for ek in ay_entries
        if ek[1] == year and author_key.endswith(ek[0]) and len(ek[0]) >= 2
    ]
    if len(suffix_matches) == 1:
        return suffix_matches[0]
    # 2. Translated full name in bibliography (e.g. 米歇尔·福柯) cited by surname in body (e.g. 福柯)
    if len(author_key) >= 2:
        translated_matches = [
            ek for ek in ay_entries
            if ek[1] == year and "·" in ek[0] and ek[0].split("·")[-1] == author_key
        ]
        if len(translated_matches) == 1:
            return translated_matches[0]
    return direct


def analyze(text: str, *, mode: str = "general", minimum_marker_coverage: float | None = None) -> dict:
    body, references, heading_line = split_document(text)
    used, numeric_findings, first_appearances = audit_numeric_citations(body)
    entries, findings = reference_entries(references, heading_line)
    findings.extend(numeric_findings)
    schemes = citation_schemes(body)
    body_ay_all, _ = extract_author_year_citations_with_secondary(body)
    valid_numeric_used = [n for n in used if 1 <= n <= 500]
    ay_placeholder_mix = bool(
        re.search(
            r"[\u4e00-\u9fff]{2,4}(?:等)?\s*[（(]\s*(?:年份待补|待补年份|作者与年份待补|待核)\s*[）)]",
            body,
        )
    )
    if len(valid_numeric_used) >= 2 and (len(body_ay_all) >= 2 or ay_placeholder_mix):
        findings.append(
            Finding(
                1,
                "high",
                "citation-structure",
                "mixed-citation-style",
                "正文同时混用顺序编码（[1]）与著者—出版年制（作者，年份）；全篇须严格统一为单一引文制式",
                f"numeric={len(valid_numeric_used)}, author_year={len(body_ay_all)}",
            )
        )
    if heading_line is not None and len(entries) <= 1:
        ref_stripped = references.strip()
        if ref_stripped and re.fullmatch(
            r"(?:\[\d+\]\s*[-–—~～]\s*\[\d+\]\s*)?[（(\[【]?(?:略|省略|此处略去|见原文|待补(?:充)?|从略)[^。\n]{0,24}[）)\]】]?\.?",
            ref_stripped,
        ):
            findings.append(
                Finding(
                    heading_line,
                    "medium",
                    "reference-structure",
                    "stub-bibliography",
                    "参考文献栏仅留“略/待补”占位空壳，未列出对应实体文献条目",
                    ref_stripped[:80],
                )
            )

    # Only enforce full-manuscript sequential order & gap checks when sequence starts at [1]
    # (prevents false alarms on single-chapter excerpts like Ch. 3 citing [19] then revisiting Ch. 1's [5]).
    used_set = set(used)
    starts_at_one = (1 in used_set) or (1 in entries)
    if starts_at_one and first_appearances:
        max_first_seen = 0
        for num, ln, raw_excerpt in first_appearances:
            if max_first_seen and num < max_first_seen:
                findings.append(
                    Finding(
                        ln,
                        "medium",
                        "citation-structure",
                        "out-of-order-numeric-citation",
                        f"编号引文 [{num}] 首次出现晚于更大编号 [{max_first_seen}]；顺序编码制须按正文首次出现先后递增编号",
                        raw_excerpt,
                    )
                )
                break
            if num > max_first_seen:
                max_first_seen = num

    has_unparsed_numeric = any(f.code == "unparsed-numeric-citation" for f in numeric_findings)
    if (
        not has_unparsed_numeric
        and len(entries) >= 2
        and 1 in entries
        and max(entries) <= 500
    ):
        missing_seq = [idx for idx in range(1, max(entries) + 1) if idx not in entries]
        if missing_seq:
            gap_preview = ", ".join(f"[{idx}]" for idx in missing_seq[:5])
            suffix = " 等" if len(missing_seq) > 5 else ""
            first_ref_line = min(ln for ln, _ in entries.values())
            findings.append(
                Finding(
                    first_ref_line,
                    "medium",
                    "reference-structure",
                    "numeric-reference-gap",
                    f"文后顺序编码参考文献存在跳号，缺失 {gap_preview}{suffix}",
                    gap_preview,
                )
            )

    for identifier in sorted(set(used) - set(entries)):
        findings.append(Finding(1, "high", "citation-mapping", "missing-reference-entry", f"正文使用 [{identifier}]，文后未找到对应编号条目", f"[{identifier}]"))
    for identifier in sorted(set(entries) - set(used)):
        line_no, content = entries[identifier]
        findings.append(Finding(line_no, "low", "citation-mapping", "unused-reference-entry", f"文后条目 [{identifier}] 未在正文编号引文中使用", content[:100]))

    ay_entries: dict[tuple[str, str], list[tuple[int, str]]] = {}
    ay_utilization: float | None = None
    ay_doi_candidates: list[tuple[str, int, str]] = []
    if references.strip():
        ay_entries, ay_findings, ay_doi_candidates = author_year_reference_entries(references, heading_line)
        findings.extend(ay_findings)
        ay_citations, secondary_originals = extract_author_year_citations_with_secondary(body)
        # Only enforce author-year bidirectional mapping when the bibliography actually lists author-year entries,
        # or when there are no numeric bibliography entries at all (pure author-year draft).
        if ay_entries or (not entries and ay_citations):
            cited_keys: dict[tuple[str, str], tuple[int, str]] = {}
            for line_no, author_key, year, raw_display in ay_citations:
                resolved_key = _resolve_chinese_ay_key(author_key, year, ay_entries)
                cited_keys.setdefault(resolved_key, (line_no, raw_display))
            resolved_secondary: dict[tuple[str, str], tuple[int, str]] = {}
            for (orig_author, orig_year), meta in secondary_originals.items():
                resolved_orig = _resolve_chinese_ay_key(orig_author, orig_year, ay_entries)
                resolved_secondary.setdefault(resolved_orig, meta)
            for key, (line_no, raw_display) in cited_keys.items():
                if key not in ay_entries:
                    findings.append(
                        Finding(
                            line_no,
                            "high",
                            "citation-mapping",
                            "missing-author-year-reference",
                            f"正文使用 ({key[0]}, {key[1]})，文后未找到对应著者—出版年条目",
                            raw_display[:100],
                        )
                    )
            for orig_key, (orig_line, orig_display) in resolved_secondary.items():
                if orig_key in ay_entries and orig_key not in cited_keys:
                    findings.append(
                        Finding(
                            orig_line,
                            "low",
                            "citation-mapping",
                            "secondary-source-listed-directly",
                            f"正文将 ({orig_key[0]}, {orig_key[1]}) 标为二手转引，但文后直接著录了该条目；请核对是否已实读原文献（GB/T 7714 未读原文献不列入文后）",
                            orig_display[:100],
                        )
                    )
            for key in sorted(set(ay_entries) - set(cited_keys) - set(resolved_secondary)):
                for line_no, content in ay_entries[key]:
                    findings.append(
                        Finding(
                            line_no,
                            "low",
                            "citation-mapping",
                            "unused-author-year-reference",
                            f"文后条目 ({key[0]}, {key[1]}) 未在正文著者—出版年引文中使用",
                            content[:100],
                        )
                    )
            if ay_entries:
                ay_utilization = len((set(cited_keys) | set(resolved_secondary)) & set(ay_entries)) / len(ay_entries)
    if ay_doi_candidates:
        numeric_dois = [(f"[{identifier}]", line_no, content) for identifier, (line_no, content) in entries.items()]
        findings.extend(_check_duplicate_dois([*numeric_dois, *ay_doi_candidates]))
        dedup_findings: list[Finding] = []
        seen_finding_keys: set[tuple[int, str, str]] = set()
        for item in findings:
            fkey = (item.line, item.code, item.excerpt)
            if item.code == "duplicate-doi" and fkey in seen_finding_keys:
                continue
            seen_finding_keys.add(fkey)
            dedup_findings.append(item)
        findings = dedup_findings

    candidates: list[tuple[int, str, bool]] = []
    for line_no, sentence in sentence_rows(body):
        if not is_claim_candidate(sentence, mode):
            continue
        marker_present = has_citation_marker(sentence)
        candidates.append((line_no, sentence, marker_present))
        if not marker_present:
            findings.append(Finding(line_no, "medium", "claim-coverage", "uncited-claim-candidate", "该论断可能需要来源支持，请结合研究语境人工判断", sentence[:100]))

    marker_covered_candidates = sum(1 for _, _, marker_present in candidates if marker_present)
    marker_coverage = marker_covered_candidates / len(candidates) if candidates else None
    if minimum_marker_coverage is not None and marker_coverage is not None and marker_coverage < minimum_marker_coverage:
        findings.append(Finding(1, "high", "citation-marker-coverage", "below-explicit-marker-minimum", f"候选论断的引用标记覆盖率 {marker_coverage:.1%} 低于明确结构口径 {minimum_marker_coverage:.1%}", "该值只表示引用标记存在；有效支持仍须核对原文和证据账本"))

    counts = Counter(used)
    top_share = max(counts.values()) / sum(counts.values()) if counts else None
    utilization = len(set(used) & set(entries)) / len(entries) if entries else None
    return {
        "summary": {
            "mode": mode,
            "schemes": sorted(schemes),
            "claim_candidates": len(candidates),
            "marker_covered_claim_candidates": marker_covered_candidates,
            "citation_marker_coverage": marker_coverage,
            "citation_occurrences": len(used),
            "unique_numeric_citations": len(set(used)),
            "listed_numeric_references": len(entries),
            "numeric_reference_utilization": utilization,
            "listed_author_year_references": len(ay_entries),
            "author_year_reference_utilization": ay_utilization,
            "top_numeric_reference_share": top_share,
            "explicit_minimum_marker_coverage": minimum_marker_coverage,
        },
        "findings": [asdict(item) for item in findings],
    }


def print_text_report(report: dict) -> None:
    summary = report["summary"]
    coverage = summary["citation_marker_coverage"]
    print(f"CITATION_MARKER_COVERAGE={'n/a' if coverage is None else f'{coverage:.1%}'} ({summary['marker_covered_claim_candidates']}/{summary['claim_candidates']})")
    print("NOTE=Marker coverage is structural only; it does not prove that a source supports the claim.")
    print(f"CITATIONS={summary['citation_occurrences']} UNIQUE={summary['unique_numeric_citations']} LISTED={summary['listed_numeric_references']}")
    for finding in report["findings"]:
        print(f"line {finding['line']}: {finding['severity']}: {finding['code']}: {finding['detail']}")
        if finding["excerpt"]:
            print(f"  {finding['excerpt']}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Read-only citation coverage and numeric-reference audit; never rewrites files.")
    parser.add_argument("files", nargs="+", help="Text/Markdown/DOCX files, or '-' for stdin.")
    parser.add_argument("--mode", choices=("general", "literature-review", "proposal"), default="general")
    parser.add_argument("--minimum-marker-coverage", type=float, help="Explicit structural marker threshold from 0 to 1; no default is assumed and semantic support is not inferred.")
    parser.add_argument("--encoding", help="Encoding for plain-text inputs.")
    parser.add_argument("--no-docx-notes", action="store_true", help="Skip automatic extraction of DOCX footnotes/endnotes.")
    parser.add_argument("--include-docx-comments", action="store_true", help="Also extract DOCX marginal comments.")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Return 1 for high structural findings or an explicit threshold failure; never rewrites.")
    args = parser.parse_args(argv)
    if args.minimum_marker_coverage is not None and not 0 <= args.minimum_marker_coverage <= 1:
        parser.error("--minimum-marker-coverage must be between 0 and 1")

    reports: list[dict] = []
    read_error = False
    for file_arg in args.files:
        try:
            path_label, content = read_text(
                file_arg,
                args.encoding,
                include_docx_notes=not args.no_docx_notes,
                include_docx_comments=args.include_docx_comments,
            )
        except InputReadError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            read_error = True
            continue
        report = analyze(content, mode=args.mode, minimum_marker_coverage=args.minimum_marker_coverage)
        report["path"] = path_label
        reports.append(report)

    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
    else:
        for report in reports:
            print(f"FILE={report['path']}")
            print_text_report(report)
    if read_error:
        return 2
    if args.strict and any(item["severity"] == "high" for report in reports for item in report["findings"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
