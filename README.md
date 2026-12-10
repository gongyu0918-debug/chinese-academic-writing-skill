# 中文论文写作 Skill

[![Version](https://img.shields.io/badge/version-0.2.5-blue)](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases/tag/v0.2.5)
[![ClawHub downloads: 3,109](https://img.shields.io/badge/ClawHub%20downloads-3%2C109-2f80ed)](https://clawhub.ai/gongyu0918-debug/chinese-academic-writing-assistant)
[![SkillHub downloads: 1.9w](https://img.shields.io/badge/SkillHub%20downloads-1.9w-2f855a)](https://skillhub.cn/skills/user_f3d82da7/chinese-academic-writing-assistant)
[![WorkBuddy installs: 2.01w](https://img.shields.io/badge/WorkBuddy%20installs-2.01w-7c3aed)](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261205KG3szjX3hTJUbUqjsrBnZ2&share_way=link&sig=EfDq68qvE9riaREQ)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

让 AI 像熟悉高校论文规范与期刊审稿口径的研究协作者一样，**严格依据你提供的材料与核验来源**，协助完成中文本科/硕士/课程论文（含博士论文分章/分节协作）、开题报告与独立文献综述的提纲、起草、导师批注修稿、去“AI 味”与机械结构、引文核对与独立审稿。

## 核心能力

- **分体裁精准成稿（告别“一套八股文”）**
  - **普通与实证论文**：打通研究缺口、假说提出（`H1/H2`）、基准估计与稳健性边界、讨论局限到结论回应的推导链条；先报核心发现再展开细节，不把三线表逐格抄成流水账。
  - **工科系统设计 / 算法实验型论文**：系统类紧扣“需求指标—总体架构—关键实现—压力测试”；算法/深度学习类贯通“问题形式化—模块设计—基线公平对齐—消融实验（Ablation）—开销与失败边界”，不写成操作说明书或源码堆砌。
  - **专硕（MPA / MBA）案例诊断型论文**：建立“案例事实 → 核心症结 → 理论成因 → 一对一针对性对策”对应链条，去掉脱离材料的万金油口号。
  - **自然实验 / 理工农医湿实验（IMRaD）**：覆盖实验材料与试剂仪器、重复数与对照分组、均值±标准差及统计检验汇报，严守实验记录不补造参数。
  - **人文史料、质性田野与法学规范**：区分多源史料立场、以分析概念统领访谈编码、支持学说/判例比较与连续页下注体例；同时支持博士论文分章/分节协作及致谢、AI 声明文字整理。
- **开题报告与文献综述专项规范**
  - **开题四类状态严格隔离**：明确区分 `已有基础`、`正在开展`、`拟开展工作` 与 `预期产出`，绝不把计划内容写成既成结论；自动剥离学院模板中的《填表说明》、示例数据与废止旧标准号（如 `GB 7714-87`）。
  - **综述不“报菜名”**：按理论脉络、机制分歧或方法演进横向对比综合；明确二手转引（正文标明“转引自”，文后仅列实际读到的文献），无来源时不硬编正文。
- **导师批注修稿与克制去“AI 味”**
  - **模糊批注直击改法**：把“太像工作总结”“综述像报菜名”“前后两张皮”“分析深度不够”拆解为具体修改动作；逐条按意见修稿时可附紧凑**意见对照表**（`意见编号 | 原文位置 | 处理状态 | 改动与依据`）。
  - **去 AI 骨架、反黑话与反句尾叠甲（起草前必读基线）**：基于分层真实中文论文语料校准，从起草源头破除“双截棍对仗小标题、分维度八股排比段、词条冒号 PPT 体”；清理非专名职场黑话与伪学术连缀空话（含短强调双引号内黑话，保留学科固有术语）；核心条件合理前置、局限集中交代，结果与分析段干脆句号收尾，不逢段必挂分号免责尾巴，熟稿顺畅处保持不动。
- **期刊/学校模板优先与现行国标护航**
  - 优先尊重目标期刊专有体例（如社科期刊书名号著者年体例、法学页下注）与学校现行有效机检细则，并以现行国标 `GB/T 7713.1-2025`（学位论文）、`GB/T 7713.2-2022`（学术论文）、`GB/T 7714-2025`（参考文献，含 `[PP]`预印本、`[DS]`数据集、`[A]`档案、`[CM]`舆图/地图等标识）与 `GB/T 6447-2025`（摘要）补位核对。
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
  - `citation_audit.py`：核对正文引文标记覆盖率（兼容顺序编码、著者—出版年、页下注与 DOCX 内置脚注）、顺序编码首次出现递增与连续性、二手“转引自”映射及文后文献双向一一对应。
  - `prose_lint.py`：定位“AI 味”模板句式、双截棍对称标题与排比骨架、职场与伪学术黑话（含短强调引号透传）、句尾分号免责叠甲、过程旁白残留及标点配对风险（仅作回读线索，不盲目改词）。
  - `manuscript_audit.py`：跨多文件排查完全重复与高重合复述长段、术语变体混用、中英文缩略词先使用后定义（支持 `--auto-abbreviations` 零配置扫描），以及 LaTeX `\label` / `\ref` 交叉引用缺失。

## 获取与安装

- **GitHub 手动安装**：前往 [v0.2.5 发布页](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases/tag/v0.2.5) 下载，将 `chinese-academic-writing-assistant` 文件夹放入所用 AI 客户端的 Skill 目录（如 `~/.agents/skills/`、`~/.claude/skills/`、`~/.codex/skills/` 等），在对话中通过 `$chinese-academic-writing-assistant` 或直接描述论文需求即可使用。
- **各平台商店**：已在 [SkillHub](https://skillhub.cn/skills/user_f3d82da7/chinese-academic-writing-assistant) 与 [ClawHub](https://clawhub.ai/gongyu0918-debug/chinese-academic-writing-assistant) 同步 `v0.2.5`（ClawHub 按平台协议约定采用 MIT-0）；[WorkBuddy 分享页](https://www.workbuddy.cn/share/asset?extra_from=&resource_type=link&shareCode=cs261205KG3szjX3hTJUbUqjsrBnZ2&share_way=link&sig=EfDq68qvE9riaREQ) 当前为 `v0.2.4`（暂缓同步）。

## 使用须知

- **学术诚信底线**：绝不编造实验数据、案例过程、参考文献或未取得的研究结论；外部文献的结果归属原文献，不冒充为本研究已完成工作。
- **能力范围说明**：不代理英文论文全文、完整投稿流程、真实数据统计有效性裁定或最终 Word 页面排版，也不提供查重率预测或 AIGC 检测规避；生成的正文与修改建议仅供参考，定稿前请作者核实所有数据、文献与学校格式要求。

## 版本与许可

- 当前版本：**`0.2.5`**（更新记录见 [Git 提交历史](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/commits/main) 与 [Releases](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases)）。
- 开源协议：[MIT License](LICENSE)（同作者姐妹仓库：[中文公文写作 Skill](https://github.com/gongyu0918-debug/chinese-official-writing-skill)）。
- 问题反馈：请提交 [GitHub Issue](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/issues)（请仅附可公开的脱敏文本与预期结果）。
