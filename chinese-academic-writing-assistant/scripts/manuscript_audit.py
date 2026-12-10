#!/usr/bin/env python3
"""Read-only whole-manuscript consistency candidate audit.

The scanner never rewrites inputs. Duplicate prose, term variants, and
abbreviation findings require contextual review; only broken LaTeX label/ref
structure is treated as a high-severity structural finding.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass

sys.dont_write_bytecode = True

from prose_lint import (
    InputReadError,
    POST_REFERENCE_HEADING,
    REFERENCE_HEADING,
    read_text,
)


LATEX_LABEL = re.compile(r"\\label\{([^{}\n]+)\}")
LATEX_REF = re.compile(r"\\(?:ref|pageref|nameref|autoref|eqref|cref|Cref|vref|Vref)\{([^{}\n]+)\}")
HEADING = re.compile(r"^\s*(?:#{1,6}\s+|\d+(?:\.\d+){1,3}\s+\S|第[一二三四五六七八九十百\d]+[章节部分]\s+)")
TABLE_ROW = re.compile(r"^\s*\|")
LATEX_CONTROL_LINE = re.compile(r"^\s*\\(?:label|ref|pageref|nameref|autoref|eqref|cref|Cref|vref|Vref)\{[^{}\n]+\}\s*$")
FENCE_LINE = re.compile(r"^ {0,3}(?P<fence>`{3,}|~{3,})(?P<info>[^\r\n]*)$")
LATEX_CODE_ENV = re.compile(r"(?s)\\begin\{(?:verbatim|Verbatim|lstlisting|minted|comment)\}.*?\\end\{(?:verbatim|Verbatim|lstlisting|minted|comment)\}")
LATEX_CODE_TOKEN = re.compile(r"\\(?P<action>begin|end)\{(?P<name>verbatim|Verbatim|lstlisting|minted|comment)\}")
INLINE_CODE = re.compile(r"`+[^`\n]*`+")
LATEX_COMMENT = re.compile(r"(?m)(?<!\\)%[^\n]*$")
INLINE_QUOTE = re.compile(r"“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|《[^》\n]*》")
URL_OR_LATEX_CMD = re.compile(r"https?://[^\s<>，。；：！？、“”‘’（）【】]+|\\(?:cite|ref|pageref|nameref|autoref|eqref|cref|Cref|vref|Vref|label|url)\w*\{[^{}\n]+\}")


@dataclass(frozen=True)
class Location:
    path: str
    line: int


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    severity: str
    category: str
    code: str
    detail: str
    excerpt: str


def normalize_prose(text: str) -> str:
    return re.sub(r"\s+", "", text).strip()


def paragraphs(text: str) -> list[tuple[int, str]]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    rows: list[tuple[int, str]] = []
    start_line = 1
    buffer: list[str] = []
    for line_no, line in enumerate(normalized.split("\n"), start=1):
        if HEADING.match(line) or TABLE_ROW.match(line) or LATEX_CONTROL_LINE.match(line):
            if buffer:
                rows.append((start_line, "\n".join(buffer).strip()))
                buffer = []
            start_line = line_no + 1
            continue
        if not line.strip():
            if buffer:
                rows.append((start_line, "\n".join(buffer).strip()))
                buffer = []
            start_line = line_no + 1
            continue
        if not buffer:
            start_line = line_no
        buffer.append(line)
    if buffer:
        rows.append((start_line, "\n".join(buffer).strip()))
    return rows


def locations(
    pattern: re.Pattern[str],
    path: str,
    text: str,
    *,
    split_commas: bool = False,
) -> dict[str, list[Location]]:
    result: dict[str, list[Location]] = defaultdict(list)
    for match in pattern.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        values = match.group(1).split(",") if split_commas else (match.group(1),)
        for value in values:
            cleaned = value.strip()
            if cleaned:
                result[cleaned].append(Location(path, line))
    return result


def mask_preserving_newlines(text: str, pattern: re.Pattern[str]) -> str:
    return pattern.sub(lambda match: re.sub(r"[^\n]", " ", match.group(0)), text)


def mask_fenced_code(text: str) -> str:
    """Mask top-level fences, including longer closers and unclosed blocks.

    CommonMark 0.31.2 section 4.5: same marker, closing run at least as long,
    up to three leading spaces, and no backticks in a backtick info string.
    """
    output: list[str] = []
    marker = ""
    minimum_length = 0
    literal_environment = ""
    for line in text.splitlines(keepends=True):
        match = FENCE_LINE.fullmatch(line.rstrip("\r\n"))
        if marker:
            output.append(re.sub(r"[^\r\n]", " ", line))
            if (match and match["fence"][0] == marker
                    and len(match["fence"]) >= minimum_length
                    and not match["info"].strip(" \t")):
                marker = ""
            continue
        if not literal_environment and match and (match["fence"][0] == "~" or "`" not in match["info"]):
            marker = match["fence"][0]
            minimum_length = len(match["fence"])
            output.append(re.sub(r"[^\r\n]", " ", line))
        else:
            output.append(line)
            # A fence inside literal LaTeX is data. Conversely, the branch
            # above ignores LaTeX commands inside a Markdown code fence.
            position = 0
            while position < len(line):
                if literal_environment:
                    end = re.search(r"\\end\{" + re.escape(literal_environment) + r"\}", line[position:])
                    if not end:
                        break
                    position += end.end()
                    literal_environment = ""
                else:
                    visible = mask_preserving_newlines(line[position:], INLINE_CODE)
                    visible = mask_preserving_newlines(visible, LATEX_COMMENT)
                    token = LATEX_CODE_TOKEN.search(visible)
                    if not token:
                        break
                    position += token.end()
                    if token["action"] == "begin":
                        literal_environment = token["name"]
    return "".join(output)


def latex_scan_text(text: str, *, strict_tex_comment: bool = True) -> str:
    masked = mask_fenced_code(text)
    patterns = (LATEX_CODE_ENV, INLINE_CODE, LATEX_COMMENT) if strict_tex_comment else (LATEX_CODE_ENV, INLINE_CODE)
    for pattern in patterns:
        masked = mask_preserving_newlines(masked, pattern)
    return masked


def mask_reference_section(text: str) -> str:
    in_references = False
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if in_references and POST_REFERENCE_HEADING.match(stripped):
            in_references = False
        if REFERENCE_HEADING.match(stripped):
            in_references = True
        if in_references:
            out.append(re.sub(r"[^\r\n]", " ", line))
        else:
            out.append(line)
    return "".join(out)


def prose_body_scan_text(
    text: str,
    *,
    mask_quotes: bool = False,
    strict_tex_comment: bool = False,
) -> str:
    masked = latex_scan_text(mask_reference_section(text), strict_tex_comment=strict_tex_comment)
    masked = mask_preserving_newlines(masked, URL_OR_LATEX_CMD)
    if mask_quotes:
        masked = mask_preserving_newlines(masked, INLINE_QUOTE)
    return masked


def parse_term_group(value: str) -> tuple[str, ...]:
    terms = tuple(dict.fromkeys(part.strip() for part in value.split("|") if part.strip()))
    if len(terms) < 2:
        raise argparse.ArgumentTypeError("--term-group needs at least two terms separated by |")
    return terms


STATE_TERM_GROUP = re.compile(r"^\s*(?:[-*+]\s*)?术语组\s*[:：]\s*(.+)$")
STATE_ABBREVIATION = re.compile(r"^\s*(?:[-*+]\s*)?缩写\s*[:：]\s*(.+)$")


def load_state_rules(
    path_arg: str, encoding: str | None
) -> tuple[list[tuple[str, ...]], list[str], list[Finding]]:
    path_label, content = read_text(path_arg, encoding)
    masked = mask_fenced_code(content)
    term_groups: list[tuple[str, ...]] = []
    abbreviations: list[str] = []
    state_findings: list[Finding] = []
    canonical_owners: dict[frozenset[str], tuple[str, int]] = {}
    for line_no, line in enumerate(masked.splitlines(), start=1):
        term_match = STATE_TERM_GROUP.match(line)
        if term_match:
            normalized_group = term_match.group(1).replace("｜", "|")
            terms = tuple(dict.fromkeys(part.strip() for part in normalized_group.split("|") if part.strip()))
            if len(terms) < 2:
                state_findings.append(
                    Finding(
                        path_label,
                        line_no,
                        "low",
                        "state-config",
                        "invalid-state-term-group",
                        "状态文件中的术语组至少需要两个不同术语，已忽略该行",
                        line.strip()[:100],
                    )
                )
                continue
            group_set = frozenset(terms)
            prev = canonical_owners.get(group_set)
            if prev is not None and prev[0] != terms[0]:
                state_findings.append(
                    Finding(
                        path_label,
                        line_no,
                        "medium",
                        "state-config",
                        "conflicting-state-term-group",
                        f"术语组与第 {prev[1]} 行的首选规范词 {prev[0]!r} 冲突",
                        line.strip()[:100],
                    )
                )
            else:
                canonical_owners.setdefault(group_set, (terms[0], line_no))
            if terms not in term_groups:
                term_groups.append(terms)
            continue
        abbr_match = STATE_ABBREVIATION.match(line)
        if abbr_match:
            for item in re.split(r"[,，|｜、;；]+", abbr_match.group(1)):
                token = item.strip()
                if token and token not in abbreviations:
                    abbreviations.append(token)
    return term_groups, abbreviations, state_findings


def _is_tex_path(path: str) -> bool:
    return path.lower().endswith((".tex", ".ltx", ".sty", ".cls", ".bib"))


def find_term_group_locations(
    documents: list[tuple[str, str]], group: tuple[str, ...]
) -> dict[str, list[Location]]:
    result: dict[str, list[Location]] = defaultdict(list)
    for path, raw_text in documents:
        text = prose_body_scan_text(
            raw_text,
            mask_quotes=True,
            strict_tex_comment=_is_tex_path(path),
        )
        candidates: list[tuple[int, int, str]] = []
        for term in group:
            candidates.extend(
                (match.start(), match.end(), term)
                for match in re.finditer(re.escape(term), text)
            )
        chosen: list[tuple[int, int]] = []
        for start, end, term in sorted(candidates, key=lambda item: (item[0], -(item[1] - item[0]))):
            if any(start < used_end and end > used_start for used_start, used_end in chosen):
                continue
            chosen.append((start, end))
            result[term].append(Location(path, text.count("\n", 0, start) + 1))
    return result


COMMON_ABBREVIATION_ALLOWLIST = frozenset(
    {
        # Roman numerals & generic labels
        "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII", "XV", "XX",
        # Well-known general, computing, publishing, database & statistical symbols
        "AI", "IT", "ID", "IP", "OS", "UI", "UX", "PC", "TV", "VR", "AR", "APP",
        "CPU", "GPU", "RAM", "ROM", "SSD", "USB", "LAN", "WAN", "WIFI", "API", "SDK",
        "PDF", "DOC", "DOCX", "PPT", "CSV", "TSV", "TXT", "PNG", "JPG", "JPEG", "GIF", "SVG",
        "HTML", "CSS", "XML", "JSON", "YAML", "SQL", "URL", "URI", "HTTP", "HTTPS", "SSH", "FTP",
        "DOI", "ISBN", "ISSN", "PMID", "ORCID", "CSTR", "CNKI",
        "GDP", "GNP", "CPI", "PPI", "PMI", "RND", "ROI", "ROE", "ROA", "IPO", "CEO", "CFO", "CTO", "COO",
        "MBA", "MPA", "MPACC", "EMBA", "PHD", "MA", "MS", "BS", "BA",
        "USA", "UK", "EU", "UN", "WHO", "WTO", "IMF", "OECD", "APEC", "ASEAN", "PRC", "RMB", "USD", "EUR",
        "SCI", "SSCI", "CSSCI", "CSCD", "EI", "IEEE", "ACM", "APA", "MLA", "GB", "GBT", "ISO",
        "DNA", "RNA", "PCR", "CT", "MRI", "ICU", "BMI",
        "SD", "SE", "CI", "OR", "HR", "RR", "DF", "SS", "ANOVA", "MANOVA", "OLS", "FE", "RE", "ST",
        "CNN", "RNN", "LSTM", "SVM", "MLP", "GAN", "NLP", "LLM", "BERT", "GPT", "DID", "GMM", "VAR", "PCA",
        "ROC", "AUC", "RMSE", "MAE", "MSE", "MAPE", "AIC", "BIC", "VIF", "SEM", "CFA", "EFA", "ERP", "EEG", "FMRI",
        "GIS", "GPS", "DEM", "NDVI", "MODIS", "CSMAR", "WIND", "CFPS", "CGSS", "CHARLS", "CHFS", "SPSS", "STATA", "MATLAB",
        "ABSTRACT", "KEYWORDS", "APPENDIX", "TABLE", "FIG", "MEAN", "MAX", "MIN", "STD", "TOTAL", "NULL", "TRUE", "FALSE",
        "REAL", "IDEA", "HIGH", "LOW", "NEW", "OLD", "ALL", "AND", "THE", "FOR",
    }
)
# Auto-discovery requires 3-8 pure uppercase letters (avoids 2-letter math/table variables & IV1/AVHRR0 noise).
# Explicit --abbreviation / --state-file still supports 2-letter abbreviations like LA.
AUTO_ABBR_CANDIDATE_RE = re.compile(r"(?<![A-Za-z0-9\\])[A-Z]{3,8}(?![A-Za-z0-9])")
TABLE_OR_META_PARA_RE = re.compile(
    r"^(?:表\s*\d|图\s*\d|Tab(?:le)?\.?\s*\d|Fig(?:ure)?\.?\s*\d|引用本文|引用格式|中图分类号|收稿日期|基金项目|作者简介|Abstract\b|Key\s*words?\b)",
    re.IGNORECASE,
)


def _prose_ngrams(compact: str) -> set[str]:
    if len(compact) < 24:
        return set()
    return {
        compact[idx : idx + width]
        for width in (2, 3)
        for idx in range(len(compact) - width + 1)
    }


def _is_predominantly_english_line(line: str) -> bool:
    cn_chars = len(re.findall(r"[\u4e00-\u9fff]", line))
    ascii_letters = len(re.findall(r"[A-Za-z]", line))
    return ascii_letters >= 20 and cn_chars < 4


def _is_table_or_meta_paragraph(paragraph: str) -> bool:
    stripped = paragraph.strip()
    if TABLE_OR_META_PARA_RE.match(stripped):
        return True
    cn_chars = len(re.findall(r"[\u4e00-\u9fff]", stripped))
    if cn_chars < 25:
        return True
    digit_star = sum(1 for ch in stripped if ch.isdigit() or ch in "*.")
    return digit_star > len(stripped) * 0.32


def discover_auto_abbreviations(documents: list[tuple[str, str]]) -> list[str]:
    counts: dict[str, int] = defaultdict(int)
    for path, raw_text in documents:
        text = prose_body_scan_text(
            raw_text,
            mask_quotes=True,
            strict_tex_comment=_is_tex_path(path),
        )
        for line in text.splitlines():
            if _is_predominantly_english_line(line):
                continue
            for match in AUTO_ABBR_CANDIDATE_RE.finditer(line):
                token = match.group(0)
                if token.endswith("S") and len(token) >= 4 and token[:-1] in counts:
                    token = token[:-1]
                if token in COMMON_ABBREVIATION_ALLOWLIST:
                    continue
                counts[token] += 1
    return [abbr for abbr, freq in counts.items() if freq >= 2]


def analyze(
    documents: list[tuple[str, str]],
    *,
    term_groups: list[tuple[str, ...]] | None = None,
    abbreviations: list[str] | None = None,
    auto_abbreviations: bool = False,
    minimum_duplicate_chars: int = 80,
) -> dict:
    findings: list[Finding] = []
    duplicate_index: dict[str, tuple[Location, str]] = {}
    substantive_paragraphs: list[tuple[Location, str, set[str]]] = []
    labels: dict[str, list[Location]] = defaultdict(list)
    refs: dict[str, list[Location]] = defaultdict(list)

    for path, text in documents:
        is_tex = _is_tex_path(path)
        body_prose = prose_body_scan_text(text, strict_tex_comment=is_tex)
        for line_no, paragraph in paragraphs(body_prose):
            key = normalize_prose(paragraph)
            if len(key) < minimum_duplicate_chars:
                continue
            loc = Location(path, line_no)
            first = duplicate_index.get(key)
            if first is not None:
                first_location, _ = first
                findings.append(
                    Finding(
                        path,
                        line_no,
                        "medium",
                        "cross-file-prose",
                        "duplicate-paragraph-candidate",
                        f"与 {first_location.path}:{first_location.line} 的长段完全重复，请核对是否为必要复现",
                        paragraph.replace("\n", " ")[:120],
                    )
                )
                continue
            duplicate_index[key] = (loc, paragraph)
            if _is_table_or_meta_paragraph(paragraph):
                continue
            grams = _prose_ngrams(re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", key))
            if len(grams) >= 24:
                for prev_loc, _, prev_grams in substantive_paragraphs:
                    shared_size = len(prev_grams & grams)
                    union_size = len(prev_grams | grams)
                    if not union_size:
                        continue
                    jaccard = shared_size / union_size
                    is_cross_file = prev_loc.path != path
                    # Calibrated on 26 flagship Chinese core journals: parallel within-file ANOVA/regression paragraphs
                    # commonly reach 0.45-0.67 Jaccard, so same-file near-dup uses a tight 0.72 ceiling while cross-file uses 0.42.
                    if (is_cross_file and shared_size >= 40 and jaccard >= 0.42) or (
                        not is_cross_file and shared_size >= 60 and jaccard >= 0.72
                    ):
                        findings.append(
                            Finding(
                                path,
                                line_no,
                                "low",
                                "cross-file-prose",
                                "near-duplicate-paragraph-candidate",
                                f"与 {prev_loc.path}:{prev_loc.line} 的长段内容高度重合，请核对是否跨节改写重复",
                                paragraph.replace("\n", " ")[:120],
                            )
                        )
                        break
                substantive_paragraphs.append((loc, paragraph, grams))
        scan_text = latex_scan_text(text)
        for label, rows in locations(LATEX_LABEL, path, scan_text).items():
            labels[label].extend(rows)
        for label, rows in locations(LATEX_REF, path, scan_text, split_commas=True).items():
            refs[label].extend(rows)

    for label, rows in labels.items():
        if len(rows) > 1:
            for row in rows[1:]:
                findings.append(
                    Finding(
                        row.path,
                        row.line,
                        "high",
                        "cross-reference",
                        "duplicate-latex-label",
                        f"LaTeX 标签 {label!r} 重复；首次位于 {rows[0].path}:{rows[0].line}",
                        label,
                    )
                )
    for label, rows in refs.items():
        if label not in labels:
            for row in rows:
                findings.append(
                    Finding(
                        row.path,
                        row.line,
                        "high",
                        "cross-reference",
                        "missing-latex-label",
                        f"引用的 LaTeX 标签 {label!r} 在已扫描文件中不存在",
                        label,
                    )
                )

    for group in term_groups or []:
        seen = find_term_group_locations(documents, group)
        if len(seen) > 1:
            canonical = group[0]
            summary = "，".join(f"{term}({len(rows)})" for term, rows in seen.items())
            first_term = next(term for term in group if term in seen)
            first = seen[first_term][0]
            findings.append(
                Finding(
                    first.path,
                    first.line,
                    "medium",
                    "terminology",
                    "term-variant-group",
                    f"同组术语同时出现：{summary}；请结合记录文件确认规范形式 {canonical!r} 及允许变体",
                    " | ".join(group),
                )
            )

    effective_abbreviations = list(dict.fromkeys(abbreviations or []))
    if auto_abbreviations:
        for candidate in discover_auto_abbreviations(documents):
            if candidate not in effective_abbreviations:
                effective_abbreviations.append(candidate)

    for abbreviation in effective_abbreviations:
        token = re.compile(rf"(?<![A-Za-z0-9]){re.escape(abbreviation)}s?(?![A-Za-z0-9])")
        definition = re.compile(
            rf"[（(][^（）()\n]{{0,80}}?(?<![A-Za-z0-9]){re.escape(abbreviation)}s?(?![A-Za-z0-9])\s*[）)]"
            rf"|(?<![A-Za-z0-9]){re.escape(abbreviation)}s?\s*[（(]\s*(?:[\u4e00-\u9fff]{{2,}}|[A-Za-z]{{3,}}\s+[A-Za-z]{{3,}})[^（）()\n]{{0,60}}[）)]"
            rf"|(?:以下)?简称\s*[“\"「]?{re.escape(abbreviation)}s?[”\"」]?"
        )
        occurrences: list[tuple[int, int, Location]] = []
        definitions: list[tuple[int, int, Location]] = []
        for document_index, (path, raw_text) in enumerate(documents):
            text = prose_body_scan_text(raw_text, strict_tex_comment=_is_tex_path(path))
            for match in token.finditer(text):
                occurrences.append((document_index, match.start(), Location(path, text.count("\n", 0, match.start()) + 1)))
            for match in definition.finditer(text):
                abbr_in_def = token.search(match.group(0))
                def_offset = match.start() + (abbr_in_def.start() if abbr_in_def else 0)
                definitions.append((document_index, def_offset, Location(path, text.count("\n", 0, def_offset) + 1)))
        if not occurrences:
            continue
        if not definitions:
            first = min(occurrences, key=lambda row: (row[0], row[1]))[2]
            findings.append(
                Finding(first.path, first.line, "medium", "abbreviation", "undefined-abbreviation-candidate", f"指定缩写 {abbreviation!r} 已使用，但已扫描文本中未找到括号定义", abbreviation)
            )
            continue
        first_use_row = min(occurrences, key=lambda row: (row[0], row[1]))
        first_definition_row = min(definitions, key=lambda row: (row[0], row[1]))
        if first_use_row[:2] < first_definition_row[:2]:
            first_use = first_use_row[2]
            first_definition = first_definition_row[2]
            findings.append(
                Finding(first_use.path, first_use.line, "medium", "abbreviation", "abbreviation-before-definition-candidate", f"指定缩写 {abbreviation!r} 在 {first_definition.path}:{first_definition.line} 定义前已经使用", abbreviation)
            )

    return {
        "summary": {
            "documents": len(documents),
            "term_groups": len(term_groups or []),
            "abbreviations": len(effective_abbreviations),
            "findings": len(findings),
        },
        "findings": [asdict(item) for item in findings],
    }


def print_text_report(report: dict) -> None:
    summary = report["summary"]
    print(f"DOCUMENTS={summary['documents']} FINDINGS={summary['findings']}")
    print("NOTE=All prose, terminology, and abbreviation findings are review candidates; files are never rewritten.")
    for finding in report["findings"]:
        print(f"{finding['path']}:{finding['line']}: {finding['severity']}: {finding['code']}: {finding['detail']}")


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Read-only multi-file manuscript consistency candidate audit; never rewrites files.")
    parser.add_argument("files", nargs="+", help="Text/Markdown/LaTeX/DOCX files, or '-' for stdin.")
    parser.add_argument("--term-group", action="append", type=parse_term_group, default=[], help="Terms separated by |; first term is the expected canonical form from the project state.")
    parser.add_argument("--abbreviation", action="append", default=[], help="Explicit abbreviation to check for definition order; repeat as needed.")
    parser.add_argument("--auto-abbreviations", action="store_true", help="Automatically discover repeated uppercase abbreviations and check first-use parenthetical definitions.")
    parser.add_argument("--state-file", help="Optional read-only paper-state.md file providing 术语组 and 缩写 lines.")
    parser.add_argument("--minimum-duplicate-chars", type=int, default=80)
    parser.add_argument("--encoding", help="Encoding for plain-text inputs.")
    parser.add_argument("--include-docx-notes", action="store_true", help="Also extract DOCX footnotes and endnotes.")
    parser.add_argument("--include-docx-comments", action="store_true", help="Also extract DOCX marginal comments.")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--strict", action="store_true", help="Return 1 only for high LaTeX cross-reference structure findings; never rewrites.")
    args = parser.parse_args(argv)
    if args.minimum_duplicate_chars < 20:
        parser.error("--minimum-duplicate-chars must be at least 20")

    documents: list[tuple[str, str]] = []
    read_error = False
    state_term_groups: list[tuple[str, ...]] = []
    state_abbreviations: list[str] = []
    state_findings: list[Finding] = []
    if args.state_file:
        if args.state_file == "-" and "-" in args.files:
            print("ERROR: --state-file '-' cannot share stdin with input files", file=sys.stderr)
            return 2
        try:
            state_term_groups, state_abbreviations, state_findings = load_state_rules(args.state_file, args.encoding)
        except InputReadError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    for file_arg in args.files:
        try:
            path_label, content = read_text(
                file_arg,
                args.encoding,
                include_docx_notes=args.include_docx_notes,
                include_docx_comments=args.include_docx_comments,
            )
        except InputReadError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            read_error = True
            continue
        documents.append((path_label, content))

    merged_term_groups = list(dict.fromkeys([*state_term_groups, *args.term_group]))
    merged_abbreviations = list(dict.fromkeys([*state_abbreviations, *args.abbreviation]))
    report = analyze(
        documents,
        term_groups=merged_term_groups,
        abbreviations=merged_abbreviations,
        auto_abbreviations=args.auto_abbreviations,
        minimum_duplicate_chars=args.minimum_duplicate_chars,
    )
    if state_findings:
        report["findings"] = [*(asdict(item) for item in state_findings), *report["findings"]]
        report["summary"]["findings"] = len(report["findings"])
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print_text_report(report)
    if read_error:
        return 2
    if args.strict and any(item["severity"] == "high" for item in report["findings"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
