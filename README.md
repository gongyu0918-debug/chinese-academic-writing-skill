# 中文论文写作 Skill

[![Version](https://img.shields.io/badge/version-0.2.3-blue)](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases/tag/v0.2.3)
[![ClawHub downloads: 2,980](https://img.shields.io/badge/ClawHub%20downloads-2%2C980-2f80ed)](https://clawhub.ai/gongyu0918-debug/chinese-academic-writing-assistant)
[![SkillHub downloads: 17,193](https://img.shields.io/badge/SkillHub%20downloads-17%2C193-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-academic-writing-assistant)
[![WorkBuddy installs: 1.92w](https://img.shields.io/badge/WorkBuddy%20installs-1.92w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261205KG3szjX3hTJUbUqjsrBnZ2&share_way=link&sig=EfDq68qvE9riaREQ)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

让 AI 像熟悉高校论文规范与期刊审稿口径的研究协作者一样，**严格依据你提供的材料与核验来源**，协助完成中文本科/硕士/课程论文（含博士论文局部章节）、开题报告与独立文献综述的提纲、起草、导师批注修稿、去“AI 味”、引文核对与独立审稿。

## 它是什么，解决什么问题

通用大模型直接写论文时，最常见的问题有四个：**凭空编造参考文献与研究结果**、**把外部文献误写成“本研究已完成”**、**全篇“首先/此外/综上所述 + 具有重要理论支撑”的 AI 腔**，以及**不懂国内开题状态、工科系统实现、专硕案例诊断与国标著录体例**。

这个 Skill 通过明确的材料边界、分体裁写作规范和本地只读检查工具，把 AI 的输出聚焦到真实可用的学术表达上：没有材料时不瞎编正文，有材料时写得扎实、克制、符合国标。

## 核心能力与实际效果

- **多学科、多体裁精准成稿（告别“一套八股文”）**
  - **普通与实证期刊/学位论文**：从研究背景与缺口、假说提出（`H1/H2`）、基准估计与稳健性边界，到讨论局限与结论回应逐级对应，结果呈现先给核心发现再展开细节，不把表格逐格抄成流水账。
  - **工科系统设计 / 算法实现型硕论**：围绕“需求指标—总体架构/核心算法—关键实现—功能与性能测试权衡”写作，不把正文写成“点击按钮弹窗”式的软件操作说明书或大段源码堆砌。
  - **专硕（MPA / MBA）案例诊断型论文**：建立“案例事实 → 核心症结 → 理论成因 → 一对一针对性对策”的完整分析链条，去掉脱离材料的万金油公文口号。
  - **人文史料、质性田野与法学规范**：区分多源史料与记录者立场、以分析概念统领田野编码、支持法学学说/判例比较与连续页下注体例；同时支持博士论文局部章节润色、审稿，以及致谢与 AI 使用声明的文字整理。
- **开题报告与独立文献综述专门规范**
  - **开题四类状态严格隔离**：清晰区分 `已有基础`、`正在开展`、`拟开展工作` 与 `预期产出`，绝不把计划内容写成既成结论；自动识别并剥离高校开题模板里的《填表说明》、示例数据与废止旧标准号（如 `GB 7714-87`）。
  - **综述不“报菜名”**：引导按理论流派、机制分歧或方法演进横向比较综合，明确二手转引（正文按本稿制式标明“转引自”，文后参考文献仅列实际读到的文献）与无来源退回边界。
- **导师批注修稿与克制去“AI 味”**
  - **模糊批注可拆解**：把“太像工作总结”“综述像报菜名”“前后两张皮”“分析深度不够”转化为具体修改动作；按导师或审稿意见改稿时，可按需在正文后生成紧凑的**意见对照表**（`意见编号 | 原文位置 | 处理状态 | 改动与依据`）。
  - **只删真套话，不瞎改专业词**：精准清理偏题外围免责、连续否定兜底、“不是……而是……”机械对仗与空壳意义尾句；保留必要的因果限定、真实研究局限和专业术语自然重复，不靠机械换同义词制造假文风。
- **现行国标基线与长稿一致性护航**
  - 依据现行国标 `GB/T 7713.1-2025`（学位论文）、`GB/T 7713.2-2022`（学术论文）、`GB/T 7714-2025`（参考文献）与 `GB/T 6447-2025`（摘要），核对题名、关键词（去掉无检索意义的泛词）、三线表与公式符号规范、顺序编码/著者—出版年制（含 APA 第 7 版差异）及必要英文部分。
  - 长稿分章或跨轮续写时，按需维护核心事实口径、术语规范与缩写首次定义顺序，避免前文后文人称、数字和结论打架。

## 怎么用（日常对话示例）

不需要背诵复杂提示词，把你现有的草稿、数据表、文献笔记或导师批注直接发过来，像跟研究助手交代任务一样说清楚即可：

- **据材料起草某节**：“这是我的实验记录和表 5-2 对比数据，帮我把第 5 章系统实现与测试一节写出来，重点写清架构取舍和指标权衡，不要写成操作步骤。”
- **按导师批注修稿**：“导师批注说我第二章文献综述‘像报菜名’、研究假说和后文脱节，附上我的文献笔记和原稿，帮我重整这一节并列一份修改对照表。”
- **去 AI 味、保原意润色**：“把这段讨论部分的 AI 套话和句尾空洞拔高删掉，里面的样本量、p 值、专业术语和研究局限一字别动。我只要修改后的正文。”
- **开题报告与状态核查**：“这是学院发的多栏开题模板和我的预调研记录，帮我按‘已有基础 / 正在开展 / 拟开展’理出研究内容与技术路线，注意别把填表说明写进正文。”
- **先审后改查找硬伤**：“先不要重写全文，只帮我按‘位置—严重度—问题—依据—修改建议’检查这篇稿子的摘要假说回应、三线表与正文数值是否一致，以及 GB/T 7714 著录格式。”
- **只有题目先搭结构**：“我准备写‘县域数字化平台对基层减负的影响’开题报告，目前只有题目，先帮我搭一版可成立的研究问题、章节框架和需要补充的材料清单。”
- **长稿合稿体检**：“这三章是分几轮写的，请帮我核查核心术语、缩写首次括号定义顺序、图表点名编号以及摘要和结论前后有没有打架。”

> **几个顺手技巧**：
> - 若只需要干净文本，直接说明“只要修改后的正文”即可；按导师批注修改时，可让 AI 附带修改对照表。
> - 默认完全离线工作；如需联网检索或核验公开文献元数据，直接在对话里明确说明“联网核验这些文献的文献信息/摘要”。
> - 轻量任务（单段润色、摘要译写、局部格式核对或单次审稿）直接快速完成；整章成稿、多章合稿等复杂任务才触发长稿结构检查与独立复核。

## 内置只读辅助脚本（Python 3 标准库，零第三方依赖）

除了对话协助，Skill 的 `scripts/` 目录自带三个**只读不改稿**的本地命令行扫描器（支持 `.md`、`.txt`、`.tex` 与 `.docx` 主文档正文，命中结果仅作人工回读线索，不替代语义判断）：

- `citation_audit.py`：统计正文论断的引文标记覆盖率，双向核对顺序编码 `[1]` 与著者—出版年制（GB/T 7714 / APA）正文引文与文后文献表是否一一对应，识别缺失条目、多余文献、公文号/代码下标干扰等。
- `prose_lint.py`：定位“AI 味”高频模板句式、空壳意义尾句成簇、连续否定兜底、过程旁白与中英文标点配对风险。
- `manuscript_audit.py`：跨多文件检查重复长段、术语变体混用、中英文缩略词是否先使用后定义，以及 LaTeX `\label` / `\ref` 交叉引用完整度。

手动运行示例：

```bash
python3 -B chinese-academic-writing-assistant/scripts/citation_audit.py draft.md --mode general --json
python3 -B chinese-academic-writing-assistant/scripts/prose_lint.py draft.md --format --structure --delivery-mode body-only --json
python3 -B chinese-academic-writing-assistant/scripts/manuscript_audit.py ch1.md ch2.md --state-file .academic-writing/paper-state.md --json
```

## 获取与安装

- **通用 Agent Skills CLI 安装**：
  ```bash
  npx skills add https://github.com/gongyu0918-debug/chinese-academic-writing-skill --skill chinese-academic-writing-assistant
  ```
- **GitHub 手动安装**：前往 [v0.2.3 发布页](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases/tag/v0.2.3) 下载或克隆本仓库，将 `chinese-academic-writing-assistant` 文件夹放入所用 AI 客户端的 Skill 目录（如 `~/.agents/skills/`、`~/.claude/skills/`、`~/.codex/skills/` 等），在对话中使用 `$chinese-academic-writing-assistant` 或直接说明论文需求即可调用。
- **各平台商店同步**：已在 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/chinese-academic-writing-assistant) 与 [ClawHub](https://clawhub.ai/gongyu0918-debug/chinese-academic-writing-assistant) 上架 `v0.2.3`（ClawHub 按平台协议约定采用 MIT-0），[WorkBuddy 分享页](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261205KG3szjX3hTJUbUqjsrBnZ2&share_way=link&sig=EfDq68qvE9riaREQ) 暂留 `v0.2.2`。

## 工作边界与使用须知

- **严格守住学术诚信边界**：绝不编造实验数据、案例过程、参考文献或未取得的研究结论；外部文献的结果归属原文献，不冒充为本研究已完成工作。
- **区分四级材料状态**：按**已读原文**、**已读摘要**、**仅元数据**与**待核验来源**分别约束可用结论深度；仅给元数据或摘要时，不外推生成原文细节或直接引语。
- **能力范围说明**：不代理英文论文全文、完整投稿流程、真实数据统计有效性裁定、最终 Word 页面/分页排版（可交由专门的文档排版工具处理版式），也不提供查重率预测或 AIGC 检测规避；生成的正文与修改建议仅供参考，最终定稿前请作者核实所有数据、文献与学校格式要求。

## 仓库结构

```text
.
├── LICENSE
├── README.md
└── chinese-academic-writing-assistant/
    ├── LICENSE.md
    ├── SKILL.md
    ├── agents/openai.yaml
    ├── references/
    │   ├── academic-writing.md             # 普通论文及实证/工科/专硕/人文章节规范
    │   ├── academic-proposal.md            # 开题报告四类状态与任务链
    │   ├── academic-literature-review.md   # 独立文献综述拆解与主题综合
    │   ├── academic-text-format.md         # 现行国标、APA 差异与必要英文规范
    │   ├── anti-ai-writing.md              # 去“AI 味”四类真问题与克制润色
    │   ├── citation-research.md            # 来源核验、逐句映射与双制式/页下注审计
    │   └── long-form-consistency.md        # 多章长稿工作记录与合稿六步一致性复核
    └── scripts/
        ├── citation_audit.py               # 只读引文覆盖与双向匹配审计
        ├── manuscript_audit.py             # 只读跨章重复、术语与缩写顺序检查
        └── prose_lint.py                   # 只读表达模板与格式残留定位
```

## 版本与许可

- 当前版本：**`0.2.3`**（历史维护记录与早期构建档案保留在 [Git 提交历史](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/commits/main) 与历史 Release 标签中）。
- 开源协议：[MIT License](LICENSE)（同作者姐妹仓库：[中文公文写作 Skill](https://github.com/gongyu0918-debug/chinese-official-writing-skill)）。
- 问题反馈：请提交 [GitHub Issue](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/issues)（请仅附可公开的脱敏文本与预期结果）。
