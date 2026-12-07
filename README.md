# 中文论文写作 Skill

[![Version](https://img.shields.io/badge/version-0.2.3-blue)](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases/tag/v0.2.3)
[![ClawHub downloads: 2,980](https://img.shields.io/badge/ClawHub%20downloads-2%2C980-2f80ed)](https://clawhub.ai/gongyu0918-debug/chinese-academic-writing-assistant)
[![SkillHub downloads: 17,193](https://img.shields.io/badge/SkillHub%20downloads-17%2C193-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-academic-writing-assistant)
[![WorkBuddy installs: 1.92w](https://img.shields.io/badge/WorkBuddy%20installs-1.92w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261205KG3szjX3hTJUbUqjsrBnZ2&share_way=link&sig=EfDq68qvE9riaREQ)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

让 AI 像熟悉高校论文规范与期刊审稿口径的研究协作者一样，**严格依据你提供的材料与核验来源**，协助完成中文本科/硕士/课程论文（含博士论文局部章节）、开题报告与独立文献综述的提纲、起草、导师批注修稿、去“AI 味”、引文核对与独立审稿。

## 核心能力

- **分体裁精准成稿（告别“一套八股文”）**
  - **普通与实证论文**：打通研究缺口、假说提出（`H1/H2`）、基准估计与稳健性边界、讨论局限到结论回应的推导链条；先报核心发现再展开细节，不把三线表逐格抄成流水账。
  - **工科系统设计 / 算法实现型论文**：紧扣“需求指标—总体架构/核心算法—关键实现—测试与指标权衡”，不把正文写成软件操作说明书或大段源码堆砌。
  - **专硕（MPA / MBA）案例诊断型论文**：建立“案例事实 → 核心症结 → 理论成因 → 一对一针对性对策”对应链条，去掉脱离材料的万金油口号。
  - **人文史料、质性田野与法学规范**：区分多源史料立场、以分析概念统领访谈编码、支持学说/判例比较与连续页下注体例；同时支持博士论文局部章节润色、审稿及致谢、AI 声明文字整理。
- **开题报告与文献综述专项规范**
  - **开题四类状态严格隔离**：明确区分 `已有基础`、`正在开展`、`拟开展工作` 与 `预期产出`，绝不把计划内容写成既成结论；自动剥离学院模板中的《填表说明》、示例数据与废止旧标准号（如 `GB 7714-87`）。
  - **综述不“报菜名”**：按理论脉络、机制分歧或方法演进横向对比综合；明确二手转引（正文标明“转引自”，文后仅列实际读到的文献），无来源时不硬编正文。
- **导师批注修稿与克制去“AI 味”**
  - **模糊批注直击改法**：把“太像工作总结”“综述像报菜名”“前后两张皮”“分析深度不够”拆解为具体修改动作；逐条按意见修稿时可附紧凑**意见对照表**（`意见编号 | 原文位置 | 处理状态 | 改动与依据`）。
  - **只删真套话，不瞎改专业词**：消除宏观时代空帽、讲义路标、偏题外围兜底、“不是……而是……”机械对仗、空壳意义尾句及非专名职场流行词；保留必要因果限定、真实局限与专业术语自然重复，熟稿顺畅处保持不动。
- **现行国标与长稿一致性护航**
  - 对照现行国标 `GB/T 7713.1-2025`（学位论文）、`GB/T 7713.2-2022`（学术论文）、`GB/T 7714-2025`（参考文献）与 `GB/T 6447-2025`（摘要），核对题名、关键词（去掉泛词）、三线表、公式符号及顺序编码 / 著者—出版年 / APA 第 7 版引文格式。
  - 分章写作或合稿时，同步核查研究口径、术语规范、缩略词首次括号定义顺序及图表结论前后呼应。

## 使用示例

安装启用后直接在对话中说明任务或调用 `$chinese-academic-writing-assistant`，把现有草稿、数据表、文献笔记或导师批注发过来即可：

- **据材料起草某节**：“这是我的实验记录和表 5-2 对比数据，帮我写出第 5 章系统实现与测试一节，重点讲清架构取舍和指标权衡，别写成操作步骤。”
- **按导师批注修稿**：“导师批注说我第二章文献综述‘像报菜名’、假说和后文脱节，附上文献笔记和原稿，帮我重整这一节并列一份修改对照表。”
- **去 AI 味、保原意润色**：“把这段讨论部分的 AI 套话和句尾空洞拔高删掉，里面的样本量、p 值、专业术语和研究局限一字别动，直接给修改后正文。”
- **开题报告与状态核查**：“这是学院的多栏开题模板和我的预调研记录，帮我按‘已有基础 / 正在开展 / 拟开展’理出研究内容与技术路线，注意别把填表说明混进正文。”
- **先审稿后修改**：“先不要重写全文，帮我检查这篇稿子的摘要假说回应、三线表与正文数值是否一致，以及 GB/T 7714 著录格式，按问题和改法列出来。”
- **只有题目先搭架子**：“准备写‘县域数字化平台对基层减负的影响’开题报告，目前只有题目，先帮我搭一版可成立的研究问题、章节框架和需要补充的材料清单。”
- **长稿合稿体检**：“这三章是分几轮写的，请核查核心术语、缩写首次括号定义顺序、图表点名编号以及摘要和结论前后有没有打架。”

> **几个小提示**：
> - 只需要修改后成稿时，直接说明“只要正文”或“直接给修改后文本”即可；仅润色局部文字、核对几条引文或单次审稿会直接快速完成，整章成稿或合稿才进一步做全文一致性与复核检查。
> - 默认完全离线工作；如需联网检索或核验公开文献元数据，在对话里直接说明“联网核验这些文献的信息/摘要”即可。

## 工作原理与内置工具

- **按任务加载，守住材料边界**：先识别文体、任务阶段与材料真实可读深度（已读原文 / 已读摘要 / 仅元数据 / 待核验），只按需加载对应学科规范与国标条目；缺实证数据时只给框架与待补清单，不虚构数据或文献。
- **3 个只读 Python 3 辅助扫描器（零第三方依赖，由 Skill 在需要时自动调用）**：
  - `citation_audit.py`：核对正文引文标记覆盖率，以及顺序编码 / 著者—出版年制（GB/T 7714 与 APA）正文与文后文献表的双向一一对应。
  - `prose_lint.py`：定位“AI 味”模板句式、空壳意义尾句成簇、过程旁白残留与中英文标点配对风险（仅作回读线索，不盲目改词）。
  - `manuscript_audit.py`：跨多文件排查重复长段、术语变体混用、中英文缩略词先使用后定义，以及 LaTeX `\label` / `\ref` 交叉引用缺失。

## 获取与安装

- **CLI 一键安装**：
  ```bash
  npx skills add https://github.com/gongyu0918-debug/chinese-academic-writing-skill --skill chinese-academic-writing-assistant
  ```
- **GitHub 手动安装**：前往 [v0.2.3 发布页](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases/tag/v0.2.3) 下载，将 `chinese-academic-writing-assistant` 文件夹放入所用 AI 客户端的 Skill 目录（如 `~/.agents/skills/`、`~/.claude/skills/`、`~/.codex/skills/` 等），在对话中通过 `$chinese-academic-writing-assistant` 或直接描述论文需求即可使用。
- **各平台商店**：已在 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/chinese-academic-writing-assistant) 与 [ClawHub](https://clawhub.ai/gongyu0918-debug/chinese-academic-writing-assistant) 同步 `v0.2.3`（ClawHub 按平台协议约定采用 MIT-0），[WorkBuddy 分享页](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261205KG3szjX3hTJUbUqjsrBnZ2&share_way=link&sig=EfDq68qvE9riaREQ) 暂留 `v0.2.2`。

## 使用须知

- **学术诚信底线**：绝不编造实验数据、案例过程、参考文献或未取得的研究结论；外部文献的结果归属原文献，不冒充为本研究已完成工作。
- **能力范围说明**：不代理英文论文全文、完整投稿流程、真实数据统计有效性裁定或最终 Word 页面排版，也不提供查重率预测或 AIGC 检测规避；生成的正文与修改建议仅供参考，定稿前请作者核实所有数据、文献与学校格式要求。

## 版本与许可

- 当前版本：**`0.2.3`**（更新记录见 [Git 提交历史](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/commits/main) 与 [Releases](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases)）。
- 开源协议：[MIT License](LICENSE)（同作者姐妹仓库：[中文公文写作 Skill](https://github.com/gongyu0918-debug/chinese-official-writing-skill)）。
- 问题反馈：请提交 [GitHub Issue](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/issues)（请仅附可公开的脱敏文本与预期结果）。
