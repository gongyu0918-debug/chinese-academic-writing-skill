import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = ROOT / "chinese-academic-writing-assistant" / "scripts" / "prose_lint.py"
SPEC = importlib.util.spec_from_file_location("academic_prose_lint", SCRIPT_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("unable to load prose_lint.py")
LINT = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = LINT
SPEC.loader.exec_module(LINT)


def pattern_ids(findings: list) -> set[str]:
    return {finding.pattern_id for finding in findings}


class ProseLintTests(unittest.TestCase):
    def test_semantic_patterns_are_candidates_not_hard_failures(self) -> None:
        text = (
            "本研究不是为了否定既有研究，而是讨论样本中的空间选择。"
            "这一变化不仅影响座位选择，而且影响停留时间。"
            "分析一方面关注设施，另一方面关注交往。"
        )
        findings = LINT.scan("draft.md", text)
        self.assertTrue({"not-but", "not-only", "two-sides"}.issubset(pattern_ids(findings)))
        self.assertTrue(all(item.severity == "low" for item in findings))
        self.assertEqual(text, text[:])

    def test_quotes_formulas_citations_and_references_are_protected(self) -> None:
        text = (
            "受访者原话为：“这不是距离问题，而是时间问题。此外，此外，此外。”[1]\n"
            "关系式 $A不是B而是C$ 与 \\cite{zhang2024} 保持原样。\n"
            "参考文献\n"
            "[1] 张三. 此外此外此外的研究[J]. 2024.\n"
        )
        findings = LINT.scan("protected.md", text, include_format=True, include_structure=True)
        self.assertNotIn("not-but", pattern_ids(findings))
        self.assertNotIn("space-before-punctuation", pattern_ids(findings))
        self.assertFalse(any(item.pattern_id == "term-discourse-marker" for item in findings))
        self.assertFalse(any(item.severity == "high" for item in findings))

    def test_frequency_counts_visible_body_without_forcing_replacement(self) -> None:
        text = "此外，材料支持甲。\n此外，材料支持乙。\n此外，材料支持丙。"
        findings = LINT.scan("frequency.md", text)
        item = next(finding for finding in findings if finding.match == "此外")
        self.assertEqual(3, item.count)
        self.assertEqual("low", item.severity)
        self.assertIn("不按阈值自动换词", item.advice)

    def test_frequency_scales_threshold_for_long_chapters(self) -> None:
        filler = "本研究团队在某县调研期间收集了访谈录音、田野笔记与档案数据，逐项核对样本口径。" * 120
        normal_long = (
            filler
            + "\n同时，第一组受访者说明了登记流程。\n同时，第二组受访者说明了核验流程。"
            + "\n同时，第三组受访者说明了复核流程。\n同时，第四组受访者说明了归档流程。"
        )
        findings_normal = LINT.scan("long-normal.md", normal_long)
        self.assertFalse(any(item.match == "同时" for item in findings_normal))

        dense_long = filler + ("\n同时，受访者补充了同质化反馈。" * 16)
        findings_dense = LINT.scan("long-dense.md", dense_long)
        dense_hit = next(item for item in findings_dense if item.match == "同时")
        self.assertEqual(16, dense_hit.count)
        self.assertIn("次/千字", dense_hit.advice)

        exact_2000 = "甲" * 1985 + "系统性" * 5
        self.assertEqual(2000, len(exact_2000))
        self.assertFalse(any(item.match == "系统性" for item in LINT.scan("exact-2000.md", exact_2000)))
        over_1999 = "甲" * 1984 + "系统性" * 5
        self.assertEqual(1999, len(over_1999))
        self.assertTrue(any(item.match == "系统性" for item in LINT.scan("over-1999.md", over_1999)))

    def test_latex_body_environments_leave_residues_visible(self) -> None:
        for environment in ("document", "abstract", "enumerate", "itemize", "description"):
            for separator in ("", "\n"):
                with self.subTest(environment=environment, separator=separator):
                    text = (
                        f"\\begin{{{environment}}}{separator}"
                        f"以下为修改后的正文。{separator}\\end{{{environment}}}"
                    )
                    self.assertIn("delivery-preface", pattern_ids(LINT.scan("draft.tex", text)))

    def test_latex_math_code_and_quotes_remain_protected(self) -> None:
        for environment in (
            "equation", "equation*", "align", "align*", "verbatim", "Verbatim",
            "lstlisting", "minted", "quote", "quotation", "thebibliography",
        ):
            for separator in ("", "\n"):
                with self.subTest(environment=environment, separator=separator):
                    text = (
                        f"\\begin{{document}}\n\\begin{{{environment}}}{separator}"
                        f"以下为修改后的正文。{separator}\\end{{{environment}}}\n"
                        "\\end{document}"
                    )
                    self.assertFalse(LINT.scan("protected.tex", text, include_format=True))

    def test_latex_protection_ends_only_at_the_matching_environment(self) -> None:
        variants = (
            "\\begin{equation}\\begin{aligned}\n以下为修改后的正文。\n"
            "\\end{aligned}\n以下为修改后的正文。\n\\end{equation}",
            "\\begin{align}\n\\end{document}\n以下为修改后的正文。\n\\end{align}",
            "\\begin{verbatim}\n\\begin{equation}\n\\end{document}\n"
            "以下为修改后的正文。\n\\end{verbatim}",
        )
        for protected in variants:
            with self.subTest(protected=protected):
                self.assertFalse(LINT.scan("protected.tex", protected))
                for separator in ("", "\n"):
                    text = protected + separator + "以下为修改后的正文。"
                    findings = LINT.scan("draft.tex", text)
                    self.assertEqual(["delivery-preface"], [item.pattern_id for item in findings])
                    self.assertEqual(len(text.splitlines()), findings[0].line)

    def test_numeric_citation_protection_preserves_marker_forms_and_long_numbers(self) -> None:
        variants = (
            "[1]", "[1, 2]", "[1-3, 5]", "[1 – 3，5—7]", "[1 2]", "[1, ]",
            "[１２３]", "[" + "1" * 10000 + "]",
        )
        for marker in variants:
            with self.subTest(marker=marker[:40]):
                self.assertTrue(all(LINT.protected_masks([marker])[0]))
                self.assertIn(
                    "delivery-preface",
                    pattern_ids(LINT.scan("draft.md", marker + "以下为修改后的正文。")),
                )

    def test_protected_latex_delimiters_do_not_hide_following_prose(self) -> None:
        variants = (
            r"\begin{verbatim}$$\end{verbatim} normal" + "\n以下为修改后的正文。",
            r'example \begin{verbatim}"\end{verbatim}' + '\n以下为修改后的正文。\n"',
            r"example \begin{equation}“\end{equation}" + "\n以下为修改后的正文。\n”",
            r"\begin{quote}\verb|$$|\end{quote} normal" + "\n以下为修改后的正文。",
            r'example \begin{quote}"\end{quote}' + '\n以下为修改后的正文。\n"',
            r"example \begin{align}" + "\n" + r"$$\end{align} normal" + "\n以下为修改后的正文。",
            r"example \begin{verbatim}" + "\n" + r'"\end{verbatim} normal' + '\n以下为修改后的正文。\n"',
        )
        for text in variants:
            with self.subTest(text=text):
                findings = LINT.scan("draft.tex", text)
                self.assertEqual(["delivery-preface"], [item.pattern_id for item in findings])
                self.assertEqual(text.splitlines().index("以下为修改后的正文。") + 1, findings[0].line)

    def test_protected_delimiters_do_not_close_active_math_or_quotes(self) -> None:
        variants = (
            '$$\n' + r"example \begin{verbatim}$$\end{verbatim}" + "\n以下为修改后的正文。\n$$",
            '"原始引文\n' + r'example \begin{verbatim}"\end{verbatim}' + '\n以下为修改后的正文。\n"',
            "“原始引文\n" + r"example \begin{equation}”\end{equation}" + "\n以下为修改后的正文。\n”",
        )
        for text in variants:
            with self.subTest(text=text):
                self.assertFalse(LINT.scan("protected.tex", text))
                findings = LINT.scan("draft.tex", text + "\n以下为修改后的正文。")
                self.assertEqual(["delivery-preface"], [item.pattern_id for item in findings])
                self.assertEqual(len(text.splitlines()) + 1, findings[0].line)

    def test_quote_lookahead_ignores_protected_closing_delimiters(self) -> None:
        for environment in ("verbatim", "equation", "align"):
            with self.subTest(environment=environment):
                text = (
                    'unpaired "\n以下为修改后的正文。\n'
                    f'example \\begin{{{environment}}}"\\end{{{environment}}}'
                )
                findings = LINT.scan("draft.tex", text)
                self.assertEqual(["delivery-preface"], [item.pattern_id for item in findings])
                self.assertEqual(2, findings[0].line)

    def test_malformed_numeric_markers_do_not_become_protected(self) -> None:
        for marker in ("[1x]", "[1z]", "[1!]", "[1,,2]", "[1--2]", "[ ]"):
            with self.subTest(marker=marker):
                self.assertFalse(any(LINT.protected_masks([marker])[0]))

    def test_long_malformed_numeric_markers_finish_within_cli_timeout(self) -> None:
        for suffix in ("x", "z", "!"):
            with self.subTest(suffix=suffix):
                text = "\n".join("[" + "1" * size + suffix + "]" for size in (28, 10000))
                result = subprocess.run(
                    [sys.executable, "-B", str(SCRIPT_PATH), "-", "--json"],
                    input=text + "\n以下为修改后的正文。",
                    check=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=5,
                )
                self.assertEqual(0, result.returncode, result.stderr)
                self.assertEqual(["delivery-preface"], [item["pattern_id"] for item in json.loads(result.stdout)])

    def test_body_with_suggestions_excludes_suggestion_term_frequency(self) -> None:
        text = (
            "研究结果与材料一致。\n\n"
            "## 补充与修改建议\n"
            "此外可补访谈材料。此外可补来源。此外可补定义。此外可补限制。"
        )
        findings = LINT.scan("suggestions.md", text, delivery_mode="body-with-suggestions")
        self.assertFalse(any(item.match == "此外" for item in findings))
        self.assertFalse(any(item.severity == "high" for item in findings))

    def test_delivery_residues_have_three_independent_variants(self) -> None:
        variants = (
            "以下为修改后的正文：研究结果见表1。",
            "本稿为给领导看的修改版。",
            "当前文本已经通过内容门禁和内部校验。",
        )
        for text in variants:
            with self.subTest(text=text):
                findings = LINT.scan("delivery.md", text, delivery_mode="body-only")
                self.assertTrue(any(item.severity == "high" for item in findings))

    def test_legitimate_academic_terms_and_suggestion_heading_are_not_residues(self) -> None:
        text = "本研究讨论内部效度与外部效度。\n\n## 补充与修改建议\n可补充访谈记录。"
        findings = LINT.scan("clean.md", text, delivery_mode="body-with-suggestions")
        self.assertFalse(any(item.category == "production-residue" for item in findings))

    def test_protected_urls_and_paths_do_not_hide_following_prose_three_variants(self) -> None:
        variants = (
            ("来源见https://example.com。以下为修改后的正文。", "delivery-preface"),
            ("数据见https://example.com/a；当前文本已经通过内容门禁。", "internal-gate"),
            ("投入/产出比不是唯一指标，而是综合指标之一。", "not-but"),
        )
        for text, expected in variants:
            with self.subTest(text=text):
                self.assertIn(expected, pattern_ids(LINT.scan("protected-boundary.md", text)))

    def test_legitimate_academic_context_is_not_high_residue(self) -> None:
        variants = (
            "训练集与测试样本分别包含80条和20条记录。",
            "实验对象通过门禁进入观察区。",
            "实验文本由AI生成，再由两名编码员盲审。",
            "本研究采用焦虑量表中文版的修改版。",
            "附录提供访谈语料脱敏版。",
        )
        for text in variants:
            with self.subTest(text=text):
                findings = LINT.scan("academic-context.md", text, delivery_mode="body-only")
                self.assertFalse(any(item.severity == "high" for item in findings))

    def test_scanning_resumes_after_references_for_three_post_sections(self) -> None:
        variants = (
            ("附录A", "以下为修改后的正文。", "delivery-preface"),
            ("致谢", "当前文本已经通过内容门禁。", "internal-gate"),
            ("后记", "本稿为给领导看的修改版。", "version-audience-label"),
        )
        for heading, residue, expected in variants:
            with self.subTest(heading=heading):
                text = f"正文。\n参考文献\n[1] 张三. 论文题名。\n{heading}\n{residue}"
                self.assertIn(expected, pattern_ids(LINT.scan("post-reference.md", text)))

    def test_format_and_structure_candidates_are_reported(self) -> None:
        text = (
            "研究结果显示甲组变化稳定。。研究,结果仍需结合样本解释（\n\n"
            "研究结果显示第一组样本主要关注空间距离和到达时间。\n\n"
            "研究结果显示第二组样本主要关注空间距离和到达时间。\n\n"
            "研究结果显示第三组样本主要关注空间距离和到达时间。"
        )
        findings = LINT.scan("structure.md", text, include_format=True, include_structure=True)
        ids = pattern_ids(findings)
        self.assertIn("repeated-punctuation", ids)
        self.assertIn("halfwidth-cn-punctuation", ids)
        self.assertIn("unbalanced-pair", ids)
        self.assertIn("repeated-paragraph-start", ids)

    def test_review_only_does_not_treat_quoted_problem_text_as_own_style(self) -> None:
        text = "| 位置 | 问题 |\n| --- | --- |\n| 第1段 | “不是甲，而是乙”缺少对照依据 |"
        findings = LINT.scan("review.md", text, delivery_mode="review-only")
        self.assertNotIn("not-but", pattern_ids(findings))

    def test_docx_reads_only_main_body(self) -> None:
        header = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:p><w:r><w:t>以下为修改后的正文</w:t></w:r></w:p></w:hdr>'
        )
        with tempfile.TemporaryDirectory() as directory:
            for index, body in enumerate(
                (
                    "以下为修改后的正文",
                    "本研究不是甲，而是乙",
                    "相关研究表明结论",
                ),
                start=1,
            ):
                with self.subTest(body=body):
                    document = (
                        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                        f'<w:body><w:p><w:r><w:t>{body}</w:t></w:r></w:p></w:body></w:document>'
                    )
                    path = Path(directory) / f"sample-{index}.docx"
                    with zipfile.ZipFile(path, "w") as archive:
                        archive.writestr("word/document.xml", document)
                        archive.writestr("word/header1.xml", header)
                    content = LINT.read_docx(path)
                    findings = LINT.scan(str(path), content)
                    self.assertIn(body, content)
                    self.assertNotIn("以下为修改后的正文", content if body != "以下为修改后的正文" else "")
                    self.assertTrue(findings)
                    self.assertEqual(1, findings[0].line)

    def test_cli_is_read_only_json_capable_and_strict_only_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "draft.md"
            path.write_text("本研究不是为了否定原研究，而是限定材料范围。", encoding="utf-8")
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            normal = subprocess.run(
                [sys.executable, "-B", str(SCRIPT_PATH), str(path), "--json"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            after_normal = hashlib.sha256(path.read_bytes()).hexdigest()
            low_strict = subprocess.run(
                [sys.executable, "-B", str(SCRIPT_PATH), str(path), "--strict"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            after_low_strict = hashlib.sha256(path.read_bytes()).hexdigest()
            path.write_text("以下为修改后的正文。", encoding="utf-8")
            high_before = hashlib.sha256(path.read_bytes()).hexdigest()
            high_strict = subprocess.run(
                [sys.executable, "-B", str(SCRIPT_PATH), str(path), "--strict"],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            after_high_strict = hashlib.sha256(path.read_bytes()).hexdigest()

        self.assertEqual(0, normal.returncode, normal.stderr)
        self.assertIsInstance(json.loads(normal.stdout), list)
        self.assertEqual(0, low_strict.returncode)
        self.assertEqual(1, high_strict.returncode)
        self.assertEqual(before, after_normal)
        self.assertEqual(before, after_low_strict)
        self.assertEqual(high_before, after_high_strict)

    def test_missing_file_returns_controlled_error(self) -> None:
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT_PATH), "definitely-missing-file.md"],
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(2, result.returncode)
        self.assertIn("文件不存在", result.stderr)

    def test_unclosed_book_title_does_not_swallow_following_residues_and_reports_unbalanced(self) -> None:
        text = (
            "第一章 绪论\n"
            "《民法典第1010条规定了相关责任。\n"
            "作为一个AI，我的思考过程如下：这充分说明了重要意义。\n"
            "此外，不是技术叠加而是制度协同。\n"
            "本研究参考了《刑法》的相关规定。\n"
        )
        findings = LINT.scan("unclosed-book.md", text, include_format=True, delivery_mode="body-only")
        ids = pattern_ids(findings)
        self.assertIn("model-identity", ids)
        self.assertIn("thought-process", ids)
        self.assertIn("not-but", ids)
        self.assertIn("unbalanced-pair", ids)

    def test_real_paper_apostrophes_headings_symbolic_citations_and_compounds(self) -> None:
        text = (
            "同时代与同时期的文献表明同时性特征明显[BrownBook]。\n"
            "方差分析结果显著(Welch’s F(2, 64.0) = 11.92, Cohen’s d = 0.78)。\n"
            "# 第五章 参 考 文 献\n"
            "[1] 张三. 此外此外此外的研究[J]. 2024.\n"
        )
        findings = LINT.scan("real-paper.md", text, include_format=True, delivery_mode="body-only")
        ids = pattern_ids(findings)
        self.assertNotIn("unbalanced-pair", ids)
        self.assertFalse(any(item.match == "同时" for item in findings))
        self.assertFalse(any(item.match == "此外" for item in findings))

    def test_cs_ai_domain_terms_and_suggestion_section_avoid_false_residue(self) -> None:
        body = (
            "表2列出动态路由结果与配置加载过程，图3对比Generator与Verifier模型输出。\n"
            "表4展示测试用例输出与提示词内容设计；实验组阅读的该文稿系由 AI 生成。\n"
            "由于视觉缺陷，盲人无法通过观察转弯的具体情况来判断转弯准确性。\n\n"
            "## 补充与修改建议\n"
            "可结合修改版与脱敏版材料进一步核实，不新增原文外事实。\n"
        )
        findings = LINT.scan("cs-paper.md", body, delivery_mode="body-with-suggestions")
        self.assertEqual([], findings)

    def test_docx_reader_skips_alternate_content_fallback_duplicates(self) -> None:
        repeated_box = "系统总体架构包含表现层、业务逻辑层与数据访问层三个核心模块，实现高内聚低耦合。" * 3
        document = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
            "<w:body><w:p><mc:AlternateContent>"
            f"<mc:Choice><w:txbxContent><w:p><w:r><w:t>{repeated_box}</w:t></w:r></w:p></w:txbxContent></mc:Choice>"
            f"<mc:Fallback><w:txbxContent><w:p><w:r><w:t>{repeated_box}</w:t></w:r></w:p></w:txbxContent></mc:Fallback>"
            "</mc:AlternateContent></w:p></w:body></w:document>"
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "diagram.docx"
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("word/document.xml", document)
            extracted = LINT.read_docx(path)
        self.assertEqual(1, extracted.count(repeated_box))


if __name__ == "__main__":
    unittest.main()
