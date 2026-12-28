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
import unicodedata
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable
from xml.etree import ElementTree

sys.dont_write_bytecode = True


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
        r"(?:毋庸置疑|不言而喻|显而易见|不言自明)",
        "核对该强判断是否由证据支持，不能用提示语替代论证。",
    ),
    (
        "low",
        "semantic-review",
        "literary-cliche-idiom",
        r"如火如荼|日新月异|方兴未艾|雨后春笋|风生水起|热火朝天|大刀阔斧|脱胎换骨|浴火重生|凤凰涅槃|画龙点睛|淋漓尽致|气势如虹|弯道超车|欣欣向荣|百花齐放|如日中天|春风化雨|耳目一新|琳琅满目|星罗棋布",
        "真实中文核心期刊几乎不使用此类文学渲染或新闻浮夸成语；宜改用平实精确的学术陈述。",
    ),
    (
        "low",
        "claim-strength-review",
        "lazy-assertion-idiom",
        r"众所周知|举足轻重|重中之重|水到渠成|顺理成章|不谋而合|美中不足|瑕不掩瑜|微不足道",
        "该成语易替代具体机制说明或文献依据；核对是否可改为具体变量关系、量级对比或引文支撑。",
    ),
    (
        "low",
        "semantic-review",
        "official-campaign-idiom",
        r"久久为功|真抓实干|迎难而上|攻坚克难|齐抓共管|行稳致远|蹄疾步稳|翻天覆地|波澜壮阔|高瞻远瞩|立行立改|举一反三|标本兼治",
        "该成语带有较强公文动员或政论色彩，真实核心期刊罕用；学术论文宜保持克制分析语态。",
    ),
    (
        "low",
        "semantic-review",
        "official-imperative-tone",
        r"(?:政府|相关部门|各部门|有关部门|地方政府|各级政府)(?:必须|务必|应当|应)?(?:高度重视|压实责任|狠抓落实|切实加强|统筹推进|凝心聚力)|(?:必须|务必)(?:压实责任|狠抓落实|统筹推进)",
        "对策或政策启示宜保持学者分析视角（围绕具体主体与机制使用“应依据……调整……/需要……/通过……降低……”等），避免切入公文动员口吻。",
    ),
    (
        "low",
        "claim-strength-review",
        "non-stat-xianzhu-fluff",
        r"(?:取得|获得|收获|实现)(?:了)?显著(?:的)?(?:成效|成果|成就|成绩)",
        "“显著”在学术论文中优先专留统计检验语义；非统计成效评价宜改为具体可观测变化或量化结果。",
    ),
    (
        "low",
        "semantic-review",
        "harsh-literature-critique",
        r"(?:既有|已有|现有|以往|前人|早期)(?:研究|文献|学者)[^。！？；\n]{0,10}(?:存在明显缺陷|存在严重不足|较为片面|过于片面|流于表面|停留在表面|严重忽视了)",
        "文献述评宜“先立后转、语境定界”（如“在……情境下尚未充分检验”），避免对前人研究作居高临下的绝对贬损。",
    ),
    (
        "low",
        "semantic-review",
        "ai-cliche-filler",
        r"不难发现|毋庸讳言|总而言之|整体而言|从某种意义上(?:来)?说|尤为重要的是|值得深思|令人担忧|引人深思|迫在眉睫|不得不说|(?:带来了|面临着?)[^，,。；;！？\n]{0,10}机遇(?:与|和)挑战|双刃剑(?![”\"」]?(?:效应|作用))",
        "真实论文极少使用此类提示套话或抽象比喻；改用直接陈述或具体机制对比。",
    ),
    (
        "low",
        "claim-strength-review",
        "proof-overclaim-hypothesis",
        r"(?:充分)?证明了(?:本文|本研究)?(?:假设|假说|普遍规律)",
        "单一样本实证通常检验、支持或验证假说，避免使用绝对化的“证明了假设/普遍规律”。",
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
    (
        "low",
        "semantic-review",
        "pseudo-academic-buzzword",
        r"双向赋能|同频共振|价值跃迁|生态闭环|走深走实|提质增效|打通最后一公里|兜牢[^，,。！？；\n]{0,12}底线|重塑[^，,。！？；\n]{0,12}新格局",
        "真实核心期刊罕用此类公文或空泛修辞词；请还原为具体主体、变量或模块间的可观测作用过程。",
    ),
    (
        "low",
        "semantic-review",
        "coined-triad-slogan",
        r"[“\"「]?[\u4e00-\u9fff]{2,6}[—－\-+＋][\u4e00-\u9fff]{2,6}(?:[—－\-+＋][\u4e00-\u9fff]{2,6})?[”\"」]?\s*(?:的)?(?:三位一体|双轮驱动|四维一体|多元协同|闭环)"
        r"|[“\"「][\u4e00-\u9fff]{2,5}[—－][\u4e00-\u9fff]{2,5}[—－][\u4e00-\u9fff]{2,5}[”\"」]\s*(?:的)?(?:新范式|新格局|新生态|新路径|新模式)",
        "核对是否为材料固有专名；避免自造三词破折号或加号口号标签替代具体机制论证。",
    ),
    (
        "medium",
        "claim-strength-review",
        "clause-drift-to-certainty",
        r"(?:可能(?:源于|在于|由于|与|反映|受|存在)|或源于|或许(?:由于|源于|与)|一种候选解释|尚待检验)[^。！？\n]{2,90}[；;，,]\s*(?:由此可见|充分说明|必然导致|必然造成|必然引发|显然表明|显然说明|直接证实|确定无疑|证实了|本质上反映|也因此必然|由此必然|也因此导致)"
        r"|(?:降低|调低|下调|压减)[^。！？；\n]{1,20}权重[^。！？；\n]{0,24}(?:将|便会|即可|必将)(?:完全|彻底)(?:消失|消除|杜绝)",
        "候选推测须覆盖整句所有分句；前半句为“可能/或源于”等推测时，分号或逗号后不应滑回“由此可见/必然导致/也因此导致/直接证实”等实然定论；对策降权也不应断言不良激励“将完全消失”。",
    ),
    (
        "medium",
        "claim-strength-review",
        "denominator-prevalence-shift",
        r"患病率[^。！？；\n]{0,20}(?<![0-9.])\d+(?:\.\d+)?\s*[%％][^。！？；\n]{0,16}[，,]\s*其中[^。！？；\n]{0,24}(?:约?占|约为)\s*(?<![0-9.])\d+(?:\.\d+)?\s*[%％]",
        "核对前项“总人群患病率”与后项“其中约占 X%”的分母是否一致，避免将普通人群患病率与患者子群内部构成比混用。",
    ),
)

VAGUE_ATTRIBUTION_RE = re.compile(
    r"(?:既有研究|已有研究|相关研究|有研究|学界普遍|有学者)(?:表明|显示|指出|认为)"
)
SENTENCE_CITATION_RE = re.compile(
    r"[\[［](?:[\d０-９]+(?:\s*[-–—－,，;；]\s*[\d０-９]+)*)[\]］]"
    r"|(?:(?<=\S)\[\^(?:en)?\d+\]|\[\^(?:en)?\d+\](?!\s*[:：]))"
    r"|(?<=[\u4e00-\u9fffA-Za-z0-9）》」”])[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳](?=[。！？，；,;.!?）)\s]|$)"
    r"|\\(?:cite[a-z*]*|footnote)\{"
    r"|[（(][^）()\n]{1,160}(?:19|20)\d{2}[a-z]?[^）()\n]{0,80}[）)]"
    r"|(?<=[\u4e00-\u9fff）)])\*(?=\s*[，,。！？；]|$)"
)

DELIVERY_PATTERNS: tuple[Pattern, ...] = (
    (
        "high",
        "production-residue",
        "model-identity",
        r"作为(?:一个)?\s*AI(?:语言模型|助手|智能体)?(?=[，,。！？：:\s]|$|我|本)(?!\s*(?:时代|系统|模型|工具|技术|平台|服务|产品|应用|算法|产业|治理|输出|生成|研发|提供|开发|辅助|驱动|赋能|主体|企业|领域|内容|数据))|我是(?:一个)?\s*AI|(?:本文|本稿|本报告|以上内容|以下内容)(?:系|是|均)?[^。\n]{0,8}由\s*AI\s*(?:起草|生成|辅助生成)|as an ai(?: language)? model",
        "删除模型身份或生成来源旁白；诚信披露应服从用户和机构要求另行处理。",
    ),
    (
        "high",
        "production-residue",
        "thought-process",
        r"我的(?:思路|推理|分析)|(?:思考|推理)过程(?:如下|是(?!否)|：|:)|内部推理|接下来我会|我将根据(?:用户|你的)要求",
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
        r"(?<!第[一二三四五六七八九十\d]版)(?<!量表)(?<!手册)(?<!中文版)(?:脱敏版|修改版|修订版)(?!本)",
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
        "high",
        "production-residue",
        "self-audit-meta-leak",
        r"(?:以上|上述|本文|本节)(?:论述|内容|正文)?(?:中)?[^。！？\n]{0,20}(?:哪些|区分了)(?:属于|来自)(?:外部|既有)?文献[^。！？\n]{0,30}(?:作者|本文)(?:框架|判断|观点)"
        r"|(?:需要说明的是|需(?:要)?明确区分|特此说明)[：:，,][^。！？\n]{0,60}来自(?:既有|外部|他人)文献[^。！？\n]{0,60}(?:属(?:于)?(?:综述)?作者的?(?:框架|分析|判断)|不属(?:于)?(?:新的)?(?:实验|实证)发现)"
        r"|(?:本稿|本文)已(?:严格)?区分(?:外部|他人)文献(?:观点)?与(?:本文|作者)(?:自身)?(?:框架|判断|发现)",
        "删除正文末尾“哪些来自文献、哪些属作者框架、不属于实验发现”式自我核稿交账元话语。",
    ),
    (
        "high",
        "production-residue",
        "note-reminder-leak",
        r"(?:写作时(?:应|须|需|要)?(?:注意|统一|保持)[^。！？\n]{1,24}(?:口径|体例|格式|制式)|按统一口径(?:写作|撰写|处理)|"
        r"验算(?:过程|如下|结果)\s*[:：]|(?:以下|此处)为(?:算术)?复算过程|笔记(?:中|里)?(?:提醒|备注|未载|仅写))",
        "删除混入正文的素材笔记提醒、写作口径嘱咐或内部算术验算过程。",
    ),
    (
        "medium",
        "production-residue",
        "prompt-compliance-narration",
        r"(?:本稿|本文|以上正文|上述正文)(?:严格|均严格)?(?:依据|基于|限定在)(?:所给|已给|提供|上述|本轮)?(?:素材|资料|笔记|材料)(?:撰写|整理|写成|范围)"
        r"|未(?:新增|编造|补充)(?:素材|材料|原文|笔记)(?:之)?外(?:的)?(?:新)?(?:文献|数据|事实|政策|信息)",
        "删除回应写作指令或自证未编造的元话语，直接以学术正文呈现。",
    ),
    (
        "medium",
        "tail-note",
        "small-print-tail",
        r"(?:以上|上述)(?:内容|说明)[^。\n]{0,32}(?:不作为(?:结论|依据)|仅供参考)|(?:小字说明|免责声明|边界说明)[：:][^\n]{0,100}",
        "核对是否为重复兜底或制作型小字说明；真实研究限制应融入对应论断。",
    ),
)

BODY_ONLY_PURITY_PATTERNS: tuple[Pattern, ...] = (
    (
        "high",
        "production-residue",
        "unresolved-placeholder-in-body",
        r"[（(\[【]\s*(?:(?:作者(?:与|和)?)?年份|作者|出处|页码|卷期|文献|数据|来源|引文|条目|详见)?\s*(?:待补(?:充|证|齐)?|待核(?:实|查|验|对)?|待确认|缺失待补)\s*[）)\]】]"
        r"|[（(]\s*(?:作者|年份|出处|页码)\s*[:：]\s*(?:待补|待核|缺失)\s*[）)]",
        "正式交付正文不应残留“（年份待补）”“（出处待核）”“[待补]”等未决占位符；缺书目时改用不编造的中性学术转述，待补清单剥离至正文之外。",
    ),
)

TRAILING_EDITORIAL_NOTE_RE = re.compile(
    r"(?m)^(?:---|===|\*\*\*)\s*\n+\s*(?:\*\*|__)?(?:注|说明|备注|编校说明|核补说明|待核事项|待核验事项|待补证提示|待补证事项|待补证说明|写作说明|参考文献核对|素材说明|素材摘录说明|后续核引|修订建议)(?:\*\*|__)?\s*[:：]"
)
STUB_BIBLIOGRAPHY_RE = re.compile(
    r"(?m)^(?:#{1,6}\s*)?参考文献\s*$\n+(?:(?:\[\d+\]\s*[-–—~～]\s*\[\d+\]\s*)?[（(\[【]?(?:略|省略|此处略去|见原文|待补(?:充)?|从略)[^。\n]{0,24}[）)\]】]?\.?\s*$)"
)
UNTRACEABLE_DATA_SOURCE_RE = re.compile(
    r"(?:数据来源|资料来源|来源)\s*[:：]\s*(?:相关权威发布|相关公开资料|公开统计资料|有关权威部门发布|相关公开报道|相关权威数据)\s*[。；;\n]?$"
)
PAGE_SPAN_ARITH_RE = re.compile(
    r"(?:页码\s*[:：]?|第)\s*(?<![0-9.])(\d{1,4})\s*[—–\-~～至到]\s*(?<![0-9.])(\d{1,4})\s*页?[，,、\s]{0,3}共\s*(?<![0-9.])(\d{1,4})\s*页"
)
PER_UNIT_COST_ARITH_RE = re.compile(
    r"(?:提升|提高|增加)\s*(?<![0-9.])(\d+(?:\.\d+)?)\s*个百分点[^。！？\n]{0,45}?(?:参数量?|耗时|延迟|速度)[^。！？\n]{0,15}?(?:增加|上升|下降|降低|消耗|代价)(?:了|约|为)?\s*(?<![0-9.])(\d+(?:\.\d+)?)[^。！？\n]{0,60}?每(?:提升|提高|增加)\s*1\s*个百分点[^。！？\n]{0,25}?(?:增加|消耗|代价|约需|对应|下降|降低)(?:了|约|为)?\s*(?<![0-9.])(\d+(?:\.\d+)?)"
)
JUDGMENT_TOTAL_CONFLICT_RE = re.compile(
    r"(?:一审|二审)?判决(?:文书|案件)?(?:总数(?:为)?|[，,]?\s*共(?:得|计|有)?)\s*(?<![0-9.])\d+\s*件[^！？\n]{0,70}(?:调解|撤诉)"
    r"|(?:一审|二审)?判决(?:案件)?总数[^。！？\n]{0,60}(?:调解|撤诉)"
)
RATIO_CI_SCALE_MISMATCH_RE = re.compile(
    r"风险(?:增加|提高|升高|上升|降低|下降)(?:了|约)?\s*(?<![0-9.])\d+(?:\.\d+)?\s*[%％]\s*[（(]\s*(?:95\s*[%％]\s*CI|CI)\s*[:：=]?\s*[012]\.\d+\s*[—–\-~～,，]\s*\d+\.\d+\s*[）)]"
)
BROKEN_ADJACENT_QUOTE_RE = re.compile(r"[，,；;]\s*”\s*“")
REVIEW_PROGRESS_HEAD_RE = re.compile(
    r"^(?:#{1,4}\s*)?(?:[一二三四五六七八九十]+、|\d+(?:\.\d+)*\s+)?[^\n]{0,20}(?:研究进展|国内外研究现状|研究现状|文献综述|前沿进展|治疗策略进展)[^\n]{0,20}$"
)
FROM_TO_PCT_ARITH_RE = re.compile(
    r"由\s*(?<![0-9.])(\d+(?:\.\d+)?)\s*(?:[\u4e00-\u9fffA-Za-z/%％]{0,6})\s*(?:降至|降到|下降至|减少至|压缩至|升至|升到|提高至|增加至|增至)\s*(?<![0-9.])(\d+(?:\.\d+)?)\s*(?:[\u4e00-\u9fffA-Za-z/%％]{0,6})\s*[（(]\s*(?:下降|降低|减少|降幅|上升|提高|增加|增幅|提升)(?:了|约|达|为)?\s*(?<![0-9.])(\d+(?:\.\d+)?)\s*[%％]\s*[）)]"
)
PP_DIFF_ARITH_RE = re.compile(
    r"(?<![0-9.])(\d+(?:\.\d+)?)\s*[%％](?![A-Za-z])[^。！？；\n]{0,28}?(?:与|和|比|较|而|但|降至|升至|提高至|增至|下降至)[^。！？；\n]{0,28}?(?<![0-9.])(\d+(?:\.\d+)?)\s*[%％](?![A-Za-z])[^。！？；\n]{0,20}?(?:落差|相差|高出|低于|提高|下降|提升|降低|增加|减少)(?:了|约|为|达)?\s*(?<![0-9.])(\d+(?:\.\d+)?)\s*个百分点"
)
BETA_SD_ARITH_RE = re.compile(
    r"(?:系数|β)\s*(?:为|=|＝)?\s*(?<![0-9.])(-?\d+\.\d+)[^。！？；\n]{0,40}?每(?:提高|增加)\s*1\s*个标准差\s*[（(]\s*(?<![0-9.])(\d+\.\d+)\s*[）)][^。！？；\n]{0,35}?(?:增加|提高|上升|下降|减少)(?:约|为)?\s*(?<![0-9.])(-?\d+\.\d+)"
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
        "semicolon-defensive-tail",
        r"[；;]\s*(?:由于|鉴于|受限于|考虑到)?[^。！？；\n]{0,48}"
        r"(?:(?:尚|仍|还|目前)(?:不能|无法|不足以)|(?:不能|无法|不足以)(?:仅凭|单凭|据此|直接据此|由此))[^。！？；\n]{0,36}"
        r"(?:推断|推定|判定|认定|判断|说明|证明|得出|确定|外推)[^。！？；\n]{0,28}(?=[。！？]|\s|$)"
        r"|[；;]\s*(?:这一|该|上述)(?:特征|机制|关系|结论|规律|效应|结果|发现)[^。！？；\n]{0,36}"
        r"(?:仍需|尚待|有待)(?:结合|进一步|后续)?[^。！？；\n]{0,24}(?:核验|检验|验证)[^。！？；\n]{0,16}(?=[。！？]|\s|$)",
        "真实论文极少在陈述段末拼接分号免责尾巴；具体成立条件宜前置入句首状语，整体推断边界集中归入研究设计或局限专节。",
    ),
    (
        "medium",
        "semantic-review",
        "protective-negative-inference",
        r"(?:(?:尚|仍|还|目前)(?:不能|无法|不足以)|(?:不能|无法|不足以)\s*(?:仅凭|单凭|据此|直接据此|由此))[^。！？；\n]{0,70}"
        r"(?:推断|推定|判定|认定|判断(?![^。！？；\n]{0,18}(?:是否|哪一|哪种|哪个))|说明|证明|得出|确定(?![^。！？；\n]{0,18}(?:是否|哪一|哪种|哪个))|外推)"
        r"|(?<!则)(?<!并)(?:不能|无法|不足以)(?:直接|简单|充分|完全|立即|据此|由此)(?:推断|推定|判定|认定|判断(?![^。！？；\n]{0,18}(?:是否|哪一|哪种|哪个))|说明|证明)"
        r"(?:[^。！？；\n]{0,50}(?:推断|推定|判定|认定|判断(?![^。！？；\n]{0,18}(?:是否|哪一|哪种|哪个))|说明|证明|得出|确定(?![^。！？；\n]{0,18}(?:是否|哪一|哪种|哪个))))?"
        r"|(?:尚|仍|还|目前)(?:不能|无法|不足以)[^，,。！？；\n]{0,40}形成[^，,。！？；\n]{0,24}(?:结论|定论|共识)"
        r"|(?:尚|仍|还|目前)(?:不能|无法|不足以)[^，,。！？；\n]{0,36}作为(?!(?:认定|裁判|定案|合法性|执法|处罚|抗辩|请求权))[^，,。！？；\n]{0,20}依据",
        "回读前文与材料：法学规范效力辨析与针对具体对象的真实研究限制应保留；无对象泛化或段末重复叠甲宜删去或归入局限专节。",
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
        "jiezhi-date-misuse",
        r"截止(?=(?:19\d{2}年|20\d{2}年|\d{1,2}月|\d{1,2}日|目前|当前|年底|月底|今日))",
        "“截止”后一般不直接接时间点；表示到某时点为止改用“截至”，或改为“××日截止”。",
    ),
    (
        "medium",
        "format",
        "jiezhi-redundancy",
        r"截至到",
        "“截至”已含“到”义，避免叠写“截至到”；改用“截至+时间点”或“到……为止”。",
    ),
    (
        "medium",
        "format",
        "approx-number-stack",
        r"(?:约|大约|近|将近)\s*[一二三四五六七八九十百千万亿\d]+(?:\.\d+)?\s*(?:个|项|名|人|家|户|件|次|处|台|套|例|份|篇|条|种|年|月|日|天|小时|万|亿|万元|亿元|元|公里|平方米|吨|%|％)?\s*(?:左右|上下|余)"
        r"|(?:超过|不足|多达)\s*[一二三四五六七八九十百千万亿\d]+(?:\.\d+)?\s*(?:个|项|名|人|家|户|件|次|处|台|套|例|份|篇|条|种|年|月|日|天|小时|万|亿|万元|亿元|元|公里|平方米|吨|%|％)?\s*(?:左右|上下)",
        "概数词“约/近/超过”与“左右/上下/余”不宜叠用（如忌“约300份左右”），请保留其一。",
    ),
    (
        "medium",
        "format",
        "bound-number-stack",
        r"(?:超过|逾|高于|大于|至少|起码|最低|不少于)\s*[一二三四五六七八九十百千万亿\d]+(?:\.\d+)?\s*(?:万|亿|万元|亿元|元|%|％|个|项|名|人|户|家|条|次|套|台|例|份|篇|年|月|日|天|小时|公里|平方米|吨)?\s*以上"
        r"|(?:不足|低于|小于|不超过|最多|至多|最高|少于)\s*[一二三四五六七八九十百千万亿\d]+(?:\.\d+)?\s*(?:万|亿|万元|亿元|元|%|％|个|项|名|人|户|家|条|次|套|台|例|份|篇|年|月|日|天|小时|公里|平方米|吨)?\s*以下",
        "界限词“超过/至少/不少于”与“以上”或“不足/低于/不超过”与“以下”语义叠床（如忌“超过50%以上”“低于0.05以下”），请保留其一。",
    ),
    (
        "medium",
        "format",
        "multiple-decrease",
        r"(?:减少|下降|降低|缩减|压缩|回落|减幅|降幅)(?:了|达|超|约|近)?\s*[一二三四五六七八九十\d]+(?:\.\d+)?\s*倍",
        "中文规范中倍数只能用于增加，下降或减少应改用百分数或分数（如“下降50%”或“降至原来的1/3”）。",
    ),
    (
        "medium",
        "format",
        "double-neg-prevent",
        r"(?:防止|避免|杜绝|严防|切忌)[^，,。；;！？\n]{0,8}(?:不再(?:发生|出现|反弹|重演|过拟合|偏移|失真|泄露|缺失)|不发生|不出现)|切忌不要",
        "“防止/避免/切忌”后接“不再/不要/不发生”易构成双重否定表意反转，请删去后置否定词。",
    ),
    (
        "medium",
        "format",
        "bad-paren-num-punct",
        r"(?m)^[ \t　]*（[0-9一二三四五六七八九十]+）[、\.．](?!（)",
        "结构层次序号“（一）”“（1）”后通常不加顿号或圆点，请直接接正文或标题。",
    ),
    (
        "low",
        "format",
        "redundant-pleonasm",
        r"(?:目前|当前)现状|(?:首次|首度)第一|互相彼此|约达\s*\d",
        "疑似语义叠床（如“目前现状”“首次第一”“约达”），请精简保留一词。",
    ),
    (
        "low",
        "format",
        "pct-range-drop-first",
        r"(?<![0-9%％\.])\d+(?:\.\d+)?\s*[—–\-~～]\s*\d+(?:\.\d+)?[%％]",
        "按 GB/T 15835，百分数区间应保留前后两个百分号（如“10%～15%”或“10%—15%”），避免省略前项百分号。",
    ),
    (
        "medium",
        "format",
        "p-value-zero",
        r"(?<![A-Za-z])[pP]\s*[=＝]\s*0\.000+(?!\d)",
        "统计软件输出 0.000 不应直接写成“p = 0.000”，请按学术规范改写为“p < 0.001”。",
    ),
    (
        "low",
        "format",
        "relative-fig-table-ref",
        r"见上图|见下图|见上表|见下表|如下图所示|如上图所示|如下表所示|如上表所示",
        "图表回指宜用明确编号（如“如图 1 所示”“见表 3-1”），避免使用易因分页错位的“上图/下表”。",
    ),
    (
        "low",
        "punctuation",
        "approx-adj-dunhao",
        r"(?<![第0-9一二三四五六七八九十])[一二三四五六七八九]、[二三四五六七八九十](?:个|年|月|天|日|次|项|类|种|名|人|家|例|份|篇|倍|成|分|小时|分钟|公里|米)",
        "按 GB/T 15835，相邻两个数字连用表示概数时不加顿号（如“三五个”“七八年”）；确指两个序号或确数除外。",
    ),
    (
        "low",
        "format",
        "date-leading-zero",
        r"(?:19|20)\d{2}年0[1-9]月|\d{1,2}月0[1-9]日",
        "中文正文日期的月、日通常不补零（如“2025年3月5日”）。",
    ),
    (
        "medium",
        "format",
        "syntax-blend-redundancy",
        r"之所以[^，,。；;！？\n]{2,28}(?:的原因|的缘故)"
        r"|之所以[^，,。；;！？\n]{2,28}是因为[^，,。；;！？\n]{1,28}(?:所?导致|所?造成|的原因|的缘故)"
        r"|(?:由于|因为)[^，,。；;！？\n]{2,24}(?:的原因|的缘故)"
        r"|围绕[^，,。；;！？\n]{2,20}为主题|本着[^，,。；;！？\n]{2,15}为原则"
        r"|(?:更加|最为|非常|极其|十分)最",
        "疑似句式杂糅或程度副词叠床（如“之所以……的原因”“由于……的原因”“围绕……为主题”“更加最”），请精简为单一完整句式。",
    ),
    (
        "medium",
        "format",
        "confusable-academic-typo",
        r"布署|担误|合法权力|一如即往|再接再励|迫不急待|不径而走|按步就班|走头无路|融汇贯通|穿流不息"
        r"|阀值|阙值|(?<!模)拟和|显着|涵概|屏弃|既使|即然|决大多数|一昧|相辅相承|不言而谕|无庸置疑|必须品|必须条件|帐号|台帐|对帐"
        r"|反应(?:出|了)(?!\s*[\d一二三四五六七八九十半数几]|物|器|堆|釜|池|速率|机理|机制|过程|条件|时间|温度|产物|体系|热|焓|熵|级数|常数|平衡|活性|效率|程度|趋势|强度|沉淀|气体|一段|片刻|良久)",
        "疑似常见学术错别字或易混词（如阀值/阙值→阈值、拟和→拟合、显着→显著、反应出/了→反映出/了、合法权力→合法权利/权益、必须品→必需品），请核改。",
    ),
    (
        "low",
        "format",
        "pct-with-classifier",
        r"(?<![0-9.])\d+(?:\.\d+)?\s*[%％]\s*个(?![体人别案性股税位中])",
        "百分数后不宜直接接量词“个”（如“6.42% 个标准差”）；改写为小数配量词（如“0.064 个标准差”）或“标准差的 6.42%”。",
    ),
    (
        "low",
        "format",
        "code-style-subscript",
        r"(?<![A-Za-z0-9_\\/])(?:(?:AP|mAP|AR|F|R|H|p|t|x|y|X|Y|L|T)_(?:[smlijk012]|50|75|max|min|avg|pre|post)|S_BET|[Pp]_interaction)(?![A-Za-z0-9_])",
        "正文中的指标或变量下标宜使用规范上下标排版（如 $\\mathrm{AP}_s$、$S_{\\mathrm{BET}}$、$P_{\\mathrm{interaction}}$、$F_1$、$R^2$），避免裸写代码风下划线。",
    ),
    (
        "low",
        "format",
        "missing-subject-through-make",
        r"(?:^|[。！？；\n][ \t\u3000]*)(?:通过|经过|由于|随着)[^，,。！？；\n]{4,40}[，,][ \t\u3000]*(?:使(?!用|命|者|馆|节)|使得|让|令)",
        "核对“通过/由于/随着……，使/让……”句式是否缺主语，必要时删去两者之一。",
    ),
)

DIRECT_QUOTE_FORMAT_PATTERNS: tuple[Pattern, ...] = (
    (
        "low",
        "punctuation",
        "direct-quote-period-outside",
        r"(?:说|道|称|指出|表示|直言|写道|认为)[：:]\s*[“「][^”」]{4,120}[”」]。",
        "按 GB/T 15834，冒号引出的独立完整直接引语，句末句号通常置于引号内（如“……。”），请核对。",
    ),
)

BOOK_TITLE_FORMAT_PATTERNS: tuple[Pattern, ...] = (
    (
        "low",
        "punctuation",
        "parallel-book-dunhao",
        r"《[^》\n]{1,40}》、\s*《[^》\n]{1,40}》",
        "按 GB/T 15834，并列书名号间无括注或修饰成分时通常直接连排不加顿号（如“《经济研究》《管理世界》”），目标期刊另有规定除外。",
    ),
    (
        "low",
        "punctuation",
        "book-mark-on-event",
        r"《[^》\n]{2,26}(?:研讨会|学术会议|交流会|座谈会|推进会|动员会|培训班|专项行动|专项整治|大赛|竞赛|演练|仪式)》",
        "学术会议、研讨会、专项行动、竞赛与演练通常使用引号或直写，不用书名号《》（书名号专用于文献、期刊、法规及已出版量表/标准）。",
    ),
    (
        "low",
        "format",
        "law-article-arab",
        r"《[^》\n]{2,24}(?:法|条例|规定|办法|解释)》第\d+条",
        "援引我国法律、法规及司法解释条文通常使用汉字数字序号（如“《民法典》第五百条”），请按目标刊物体例核对。",
    ),
)

# Empirical word thresholds calibrated on real Chinese core journal papers.
# Natural connectors ("因此/进一步/协同/本研究") keep real-paper headroom; AI-heavy
# fillers ("此外/与此同时/不仅如此/由此可见/本质上/换言之/总体而言") use tight ceilings.
# Workplace/officialdom jargons are audited separately in JARGON_TERMS without per-1k dilution.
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
}

# Non-specialist workplace/policy buzzwords absent or near-zero in flagship Chinese core journals.
# Audited without length dilution so long chapters cannot hide scattered buzzwords.
# Note: "倒逼" is a standard economics/policy term in top Chinese journals (0.25/10k in calibration) and excluded here;
# "颗粒度" is exempted when used in technical compounds (时间/空间/数据/特征颗粒度).
JARGON_TERMS: tuple[str, ...] = (
    "抓手",
    "痛点",
    "堵点",
    "卡点",
    "颗粒度",
    "多措并举",
    "靶向发力",
    "拉通",
    "拉齐",
    "组合拳",
)
TECH_GRANULARITY_PREFIX_RE = re.compile(
    r"(?:时间|空间|数据|特征|任务|模型|计算|分析|观测|指标|网格|像素|时空|语义|词|句|细|粗)$"
)
LIMITATIONS_SECTION_HEADING_RE = re.compile(
    r"(?:研究局限|局限与展望|不足与展望|不足与局限|局限性|研究不足|限制与展望|局限与未来|局限和展望)"
)
LEGIT_LIST_CONTEXT_RE = re.compile(
    r"(?:边际贡献|主要贡献|创新点|主要创新|研究假说|研究假设|假设提出|变量定义|变量说明|变量选取|"
    r"指标体系|指标说明|问卷维度|维度划分|研究目标|研究内容|技术路线|需求分析|功能需求|性能指标|"
    r"算法步骤|对策建议|政策启示|政策建议|优化方案|改进措施|章节安排|结构安排|论文结构)"
)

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
SUGGESTION_HEADING = re.compile(r"^\s*(?:#{1,6}\s*)?(?:补充与修改建议|导师批注提取)\s*$")
LIST_OR_HEADING = re.compile(
    r"^\s*(?:#{1,6}\s+|[-*+]\s+|•\s+|\d+[.)、]\s+|\d+(?:\.\d+){1,3}\s+\S"
    r"|第[一二三四五六七八九十百\d]+[章节部分]\s+|[一二三四五六七八九十]+、)"
)
SHORT_HEADING_OR_CAPTION_RE = re.compile(
    r"^\s*(?:\*\*|__)?(?:"
    r"[（(][一二三四五六七八九十]+[)）]"
    r"|[（(]\d+[)）]\s*[\u4e00-\u9fff]"
    r"|第[一二三四五六七八九十百\d]+[章节部分]"
    r"|[一二三四五六七八九十]+[、.．]"
    r"|[1-9]\d*(?:\.\d+){1,3}(?:\s+\S|(?=[\u4e00-\u9fffA-Za-z“（(]))"
    r"|(?:0|[1-9]|1\d)\s+(?!(?:年|月|日|个|名|人|例|次|倍|卷|期|页|万|亿|元|家|户|条|项|组|份|台|套|件|处))[\u4e00-\u9fff]{2,24}"
    r"|(?:表|图|Table|Fig\.?)\s*\d"
    r"|\\(?:chapter|(?:sub){0,2}section)\*?\{"
    r"|(?:摘要|内容提要|引言|绪论|文献综述|文献述评|理论分析|研究设计|实证结果|实证分析|机制检验|稳健性检验|"
    r"讨论|讨论与启示|研究局限|研究局限与展望|结语|结论|主要结论|政策建议|政策启示|对策建议|对策与建议|"
    r"结论[与和及](?:建议|政策建议|对策|启示|展望)|启示与建议|相关建议|总结[与和及](?:建议|展望))\s*(?:\*\*|__)?$"
    r")"
)
KEYWORDS_LINE_RE = re.compile(r"^\s*(?:\*\*|__)?(?:关键词|关键字|Keywords?)\s*[：:]", re.IGNORECASE)
POLICY_EXEMPT_HEADING_RE = re.compile(
    r"(?:政策启示|政策建议|对策建议|对策与建议|结语|研究结论|主要结论|"
    r"结论[与和及](?:建议|政策建议|对策|启示|展望)|启示与建议|相关建议|总结[与和及](?:建议|展望)|^结论$)"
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
        r"(?:(?<=\S)\[\^(?:en)?\d+\]|\[\^(?:en)?\d+\](?!\s*[:：]))",
        r"\[[A-Za-z][A-Za-z0-9_:-]{2,39}\](?!\()",
        r"[（(][^()（）\n]{0,36}(?:19|20)\d{2}[a-z]?[^()（）\n]{0,36}[）)]",
        r"[A-Za-z]:\\[^\s，。；：！？<>]+|(?<![\w\u4e00-\u9fff])/(?:[^/\s，。；：！？<>]+/)+[^/\s，。；：！？<>]+",
    )
)
ENGLISH_APOSTROPHE = re.compile(r"(?<=[A-Za-z0-9])’(?=[A-Za-z0-9]|\s|[,.;:)!?])")
COMPOUND_TONGSHI_SUFFIX = re.compile(r"^(?:代|期|性|段|间|刻)")


DIRECT_QUOTE_LEAD_RE = re.compile(
    r"(?:(?:原话|指出|认为|写道|所言|说道?|表示|称|提到|记载|规定|坦言|强调|反映|回答|提出|定义|称为|简称|所谓|概括为|表述为|命名为)(?:为|是|道|说)?[：:，,]?|[：:])\s*$"
)
DIRECT_QUOTE_TAIL_RE = re.compile(
    r"^\s*(?:\[\d|\\cite|\[\^(?:en)?\d+\]|[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]|[（(][^）)\n]{1,40}(?:19|20)\d{2}|(?:列为|写入|确立为|载入)|的(?:目标|要求|任务|战略|部署|方针|理念))"
)
CLAUSE_PUNCT_IN_QUOTE_RE = re.compile(r"[，,；;。！？!?]")


def _xml_attr(element: ElementTree.Element, local_name: str) -> str:
    for key, value in element.attrib.items():
        if key == local_name or key.endswith("}" + local_name):
            return value
    return ""


def _collect_docx_paragraph_text(
    element: ElementTree.Element,
    pieces: list[str],
    *,
    include_note_refs: bool = False,
) -> None:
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
        elif include_note_refs and tag in ("footnoteReference", "endnoteReference"):
            note_id = _xml_attr(child, "id")
            if note_id and note_id not in ("-1", "0"):
                prefix = "en" if tag == "endnoteReference" else ""
                pieces.append(f"[^{prefix}{note_id}]")
        else:
            _collect_docx_paragraph_text(child, pieces, include_note_refs=include_note_refs)


def _extract_docx_table_rows(
    tbl_element: ElementTree.Element,
    paragraphs: list[str],
    *,
    include_note_refs: bool = False,
) -> None:
    for child in tbl_element:
        if child.tag.rsplit("}", 1)[-1] != "tr":
            continue
        cells: list[str] = []
        for tc in child:
            if tc.tag.rsplit("}", 1)[-1] != "tc":
                continue
            cell_paras: list[str] = []
            _walk_docx_paragraphs(tc, cell_paras, include_note_refs=include_note_refs)
            cell_text = " ".join(p.strip() for p in cell_paras if p.strip()).replace("|", "｜")
            cells.append(cell_text)
        if any(cells):
            paragraphs.append("| " + " | ".join(cells) + " |")


def _walk_docx_paragraphs(
    element: ElementTree.Element,
    paragraphs: list[str],
    *,
    include_note_refs: bool = False,
) -> None:
    for child in element:
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "Fallback":
            continue
        if tag == "tbl":
            _extract_docx_table_rows(child, paragraphs, include_note_refs=include_note_refs)
        elif tag == "p":
            pieces: list[str] = []
            _collect_docx_paragraph_text(child, pieces, include_note_refs=include_note_refs)
            paragraphs.append("".join(pieces))
            # Also collect paragraphs inside any nested textboxes once, without duplicating Fallback
            for sub in child:
                if sub.tag.rsplit("}", 1)[-1] != "Fallback":
                    _walk_docx_paragraphs(sub, paragraphs, include_note_refs=include_note_refs)
        else:
            _walk_docx_paragraphs(child, paragraphs, include_note_refs=include_note_refs)


def _extract_docx_notes(archive: zipfile.ZipFile, part_name: str, prefix: str = "") -> list[str]:
    if part_name not in archive.namelist():
        return []
    try:
        root = ElementTree.fromstring(archive.read(part_name))
    except ElementTree.ParseError:
        return []
    notes: list[str] = []
    for item in root:
        tag = item.tag.rsplit("}", 1)[-1]
        if tag not in ("footnote", "endnote"):
            continue
        note_type = _xml_attr(item, "type")
        note_id = _xml_attr(item, "id")
        if note_type in ("separator", "continuationSeparator", "continuationNotice") or note_id in ("", "-1", "0"):
            continue
        paras: list[str] = []
        _walk_docx_paragraphs(item, paras)
        joined = " ".join(p.strip() for p in paras if p.strip())
        if joined:
            notes.append(f"[^{prefix}{note_id}]: {joined}")
    return notes


def _extract_docx_comments(archive: zipfile.ZipFile) -> list[str]:
    if "word/comments.xml" not in archive.namelist():
        return []
    try:
        root = ElementTree.fromstring(archive.read("word/comments.xml"))
    except ElementTree.ParseError:
        return []
    comments: list[str] = []
    for item in root:
        if item.tag.rsplit("}", 1)[-1] != "comment":
            continue
        cid = _xml_attr(item, "id") or "?"
        author = _xml_attr(item, "author") or "批注"
        paras: list[str] = []
        _walk_docx_paragraphs(item, paras)
        joined = " ".join(p.strip() for p in paras if p.strip())
        if joined:
            comments.append(f"- [批注 #{cid} | {author}]: {joined}")
    return comments


def read_docx(
    path: Path,
    *,
    include_notes: bool = False,
    include_comments: bool = False,
) -> str:
    """Read main DOCX body and table/textbox paragraphs (optionally footnotes/endnotes and comments), excluding headers/footers."""
    notes_lines: list[str] = []
    comment_lines: list[str] = []
    try:
        with zipfile.ZipFile(path) as archive:
            if "word/document.xml" not in archive.namelist():
                raise InputReadError(f"DOCX 缺少正文 XML: {path}")
            root = ElementTree.fromstring(archive.read("word/document.xml"))
            if include_notes:
                notes_lines.extend(_extract_docx_notes(archive, "word/footnotes.xml", ""))
                notes_lines.extend(_extract_docx_notes(archive, "word/endnotes.xml", "en"))
            if include_comments:
                comment_lines.extend(_extract_docx_comments(archive))
    except FileNotFoundError as exc:
        raise InputReadError(f"文件不存在: {path}") from exc
    except zipfile.BadZipFile as exc:
        raise InputReadError(f"文件损坏或不是有效 DOCX: {path}") from exc
    except ElementTree.ParseError as exc:
        raise InputReadError(f"DOCX 正文 XML 无法解析: {path}") from exc
    except OSError as exc:
        raise InputReadError(f"无法读取 DOCX: {path}: {exc}") from exc

    paragraphs: list[str] = []
    _walk_docx_paragraphs(root, paragraphs, include_note_refs=True)
    non_empty = [p for p in paragraphs if p.strip()]
    sections = ["\n\n".join(non_empty)]
    if notes_lines:
        sections.append("\n\n".join(notes_lines))
    if comment_lines:
        sections.append("## 导师批注提取\n" + "\n".join(comment_lines))
    return "\n\n".join(sections)


def read_text(
    path_arg: str,
    encoding: str | None,
    *,
    include_docx_notes: bool = False,
    include_docx_comments: bool = False,
) -> tuple[str, str]:
    if path_arg == "-":
        return "<stdin>", sys.stdin.read()

    path = Path(path_arg)
    if path.suffix.lower() == ".docx":
        return str(path), read_docx(
            path,
            include_notes=include_docx_notes,
            include_comments=include_docx_comments,
        )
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


def protected_masks(
    lines: list[str],
    *,
    protect_book_titles: bool = True,
    protect_quotes: bool = True,
) -> list[list[bool]]:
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

    quote_pairs: dict[str, str] = {"“": "”", "‘": "’", '"': '"', "「": "」", "『": "』"} if protect_quotes else {}
    if protect_book_titles:
        quote_pairs["《"] = "》"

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
                inner = available[left + 1 : right]
                if (
                    symbol in ("“", "「")
                    and 1 <= len(inner) <= 16
                    and not CLAUSE_PUNCT_IN_QUOTE_RE.search(inner)
                    and not DIRECT_QUOTE_LEAD_RE.search(line[max(0, left - 14) : left])
                    and not DIRECT_QUOTE_TAIL_RE.match(line[right + 1 : min(len(line), right + 42)])
                ):
                    # Short unattributed emphasis/concept quotes stay visible so quoted buzzwords
                    # (e.g. “痛点”, “抓手”, “技术赋能—制度重构—生态闭环”) are not silently exempted.
                    index = right + 1
                    continue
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


def _line_in_limitations_section(lines: list[str], line_limit: int) -> list[bool]:
    """Track whether each line falls inside a dedicated Limitations/Outlook section."""
    flags = [False] * line_limit
    in_lim = False
    for idx in range(line_limit):
        stripped = lines[idx].strip()
        if stripped and len(stripped) <= 48 and not stripped.endswith(("。", "；", "，")) and (
            stripped.startswith("#")
            or LIST_OR_HEADING.match(stripped)
            or re.match(r"^(?:[（(][一二三四五六七八九十\d]+[)）]|[一二三四五六七八九十]+[、.．])\s*\S", stripped)
        ):
            in_lim = bool(LIMITATIONS_SECTION_HEADING_RE.search(stripped))
        flags[idx] = in_lim
    return flags


def add_pattern_findings(
    findings: list[Finding],
    path_label: str,
    lines: list[str],
    visible: list[str],
    patterns: tuple[Pattern, ...],
    line_limit: int,
    *,
    exempt_limitations_ids: frozenset[str] = frozenset(),
) -> None:
    compiled = [(severity, category, pattern_id, re.compile(regex, re.IGNORECASE), advice)
                for severity, category, pattern_id, regex, advice in patterns]
    lim_flags = _line_in_limitations_section(lines, line_limit) if exempt_limitations_ids else None
    for line_index, candidate in enumerate(visible[:line_limit]):
        for severity, category, pattern_id, regex, advice in compiled:
            if lim_flags is not None and lim_flags[line_index] and pattern_id in exempt_limitations_ids:
                continue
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


def _sentence_bounds_outside_parens(raw_line: str, start: int, end: int) -> tuple[int, int]:
    """Find enclosing sentence boundaries without splitting on semicolons inside citation parentheses."""
    depth = 0
    sent_start = 0
    for idx in range(start):
        ch = raw_line[idx]
        if ch in "(（[［":
            depth += 1
        elif ch in ")）]］":
            depth = max(0, depth - 1)
        elif depth == 0 and ch in "。！？；":
            sent_start = idx + 1
    depth = 0
    for idx in range(sent_start, end):
        ch = raw_line[idx]
        if ch in "(（[［":
            depth += 1
        elif ch in ")）]］":
            depth = max(0, depth - 1)
    sent_end = len(raw_line)
    for idx in range(end, len(raw_line)):
        ch = raw_line[idx]
        if ch in "(（[［":
            depth += 1
        elif ch in ")）]］":
            depth = max(0, depth - 1)
        elif depth == 0 and ch in "。！？；":
            sent_end = idx + 1
            break
    return sent_start, sent_end


VAGUE_PRIOR_GENERALIZATION_RE = re.compile(
    r"(?:既有|已有|现有|以往|先前|前期)(?:研究|文献|学者)(?:多|大多|普遍|一般|往往|主要)(?:采用|基于|集中于|聚焦于|侧重|局限|存在|忽略|未|缺乏|依赖|认为|指出|显示|表明)"
)


def vague_attribution_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
) -> list[Finding]:
    """Flag vague attributions unless the enclosing sentence already contains a citation."""
    findings: list[Finding] = []
    uncited_gen_hits: list[tuple[int, int, str, str]] = []
    for line_index, candidate in enumerate(visible[:line_limit]):
        raw_line = lines[line_index]
        for match in VAGUE_ATTRIBUTION_RE.finditer(candidate):
            if not match.group(0).startswith("学界普遍"):
                sent_start, sent_end = _sentence_bounds_outside_parens(raw_line, match.start(), match.end())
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
        for match in VAGUE_PRIOR_GENERALIZATION_RE.finditer(candidate):
            sent_start, sent_end = _sentence_bounds_outside_parens(raw_line, match.start(), match.end())
            if SENTENCE_CITATION_RE.search(raw_line[sent_start:sent_end]):
                continue
            uncited_gen_hits.append(
                (line_index + 1, match.start() + 1, raw_line[match.start() : match.end()], raw_line.strip()[:56])
            )
    if len(uncited_gen_hits) >= 2:
        ln, col, mtxt, ex_line = uncited_gen_hits[0]
        findings.append(
            Finding(
                path=path_label,
                line=ln,
                column=col,
                severity="low",
                category="evidence-review",
                pattern_id="uncited-prior-studies-generalization",
                match=mtxt,
                count=len(uncited_gen_hits),
                excerpt=ex_line,
                advice=f"全稿出现 {len(uncited_gen_hits)} 处无引文支撑的“既有/已有研究多……”概括断言；请保留原引文标号或限定在已读材料范围。",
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


def jargon_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
) -> list[Finding]:
    """Flag workplace/policy buzzwords without per-1k length dilution."""
    findings: list[Finding] = []
    single_hits: list[tuple[str, int, int]] = []
    for term in JARGON_TERMS:
        positions: list[tuple[int, int]] = []
        for line_index, line in enumerate(visible[:line_limit]):
            start = 0
            while True:
                column = line.find(term, start)
                if column == -1:
                    break
                if term == "颗粒度" and TECH_GRANULARITY_PREFIX_RE.search(lines[line_index][max(0, column - 4) : column]):
                    start = column + len(term)
                    continue
                positions.append((line_index, column))
                start = column + len(term)
        if len(positions) >= 2:
            line_index, column = positions[0]
            findings.append(
                Finding(
                    path=path_label,
                    line=line_index + 1,
                    column=column + 1,
                    severity="low",
                    category="frequency-review",
                    pattern_id="term-jargon",
                    match=term,
                    count=len(positions),
                    excerpt=excerpt(lines[line_index], column, column + len(term)),
                    advice=(
                        f"非专名职场/公文流行词在可见区出现 {len(positions)} 次；"
                        "除非系研究材料固有专名，宜转为平实准确的学术表达。"
                    ),
                )
            )
        elif len(positions) == 1:
            single_hits.append((term, positions[0][0], positions[0][1]))

    if len(single_hits) >= 2:
        first_term, line_index, column = single_hits[0]
        matched_terms = "、".join(item[0] for item in single_hits[:6])
        findings.append(
            Finding(
                path=path_label,
                line=line_index + 1,
                column=column + 1,
                severity="low",
                category="semantic-review",
                pattern_id="jargon-cluster",
                match=matched_terms,
                count=len(single_hits),
                excerpt=excerpt(lines[line_index], column, column + len(first_term)),
                advice=(
                    f"全文成簇散落 {len(single_hits)} 类职场/公文流行词（{matched_terms}）；"
                    "核对是否可还原为具体学术概念与机制表述。"
                ),
            )
        )
    return findings


SUBHEADING_LINE_RE = re.compile(
    r"^\s*(?:#{1,6}\s*(?:(?:\d+(?:\.\d+){0,3}|[一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十\d]+[)）])\s*)?"
    r"|(?:\d+\.\d+(?:\.\d+)?|[一二三四五六七八九十]+、|[（(][一二三四五六七八九十]+[)）])\s*)"
    r"([\u4e00-\u9fffA-Za-z0-9“”‘’：:—－\-、，\s]{4,44})\s*$"
)
SYMMETRIC_COLON_HEADING_RE = re.compile(
    r"^[\u4e00-\u9fff]{2,6}[与和及、][\u4e00-\u9fff]{2,6}\s*(?:[：:]|[—－]{1,2})\s*[\u4e00-\u9fff]{4,22}$"
)
DIMENSION_STARTER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("在…层面/维度/方面", re.compile(r"^在[\u4e00-\u9fff]{2,8}(?:层面|维度|方面)[，,]")),
    ("从…视角/角度/维度看", re.compile(r"^从[\u4e00-\u9fff]{2,10}(?:视角|角度|维度|层面)(?:看|来看|而言)?[，,]")),
)
COLON_LABEL_LINE_RE = re.compile(
    r"^\s*(?:[-*+•]\s*|[（(]?\d+[)）、.．]\s*|[一二三四五六七八九十]+[、.．]\s*|其[一二三四五六][，,、]\s*)"
    r"(?:\*\*|__)?[\u4e00-\u9fff]{2,12}(?:\*\*|__)?[：:]\s*\S{14,}"
)
ROTATING_ROADSIGN_RE = re.compile(
    r"^(?:此外|另外|同时|与此同时|进一步(?:地|来看|而言)?|不仅如此|除此之外|"
    r"因此|因而|由此|由此可见|故而|从而|进而|"
    r"然而|但是|不过|相反|相比之下|相较而言|与之相比|"
    r"具体而言|具体来说|总体而言|整体而言|总体来看|综上|综上所述|总而言之|"
    r"基于此|鉴于此|换言之|简而言之|值得注意的是|需要指出的是|不可否认|事实上|"
    r"可见|据此|为此|在此基础上|在此背景下)[，,、：:]"
)
FOOTNOTE_BLOCK_RE = re.compile(
    r"^\s*(?:[\u2460-\u2473]|\[\^(?:en)?\d+\]\s*[:：]|〔\d+〕|前引\s*[〔\[]"
    r"|\(\d+\)\s*(?:参见|转引自|同上|同前|See\b|Cf\.))"
)
GENERIC_ANCHOR_ACRONYMS = frozenset({
    "AI", "IT", "IP", "PR", "HR", "KPI", "ESG", "GDP", "WTO", "OECD", "NGO",
    "PPP", "B2B", "B2C", "O2O", "SAAS", "IOT", "VR", "AR", "XR", "ICT", "APP",
})
CONCRETE_ANCHOR_RE = re.compile(
    r"\d|(?<=[\u4e00-\u9fffA-Za-z0-9）》」”])[\u2460-\u2473](?=[。！？，；,;.!?）)\s]|$)|"
    r"(?:(?<=\S)\[\^(?:en)?\d+\]|\[\^(?:en)?\d+\](?!\s*[:：]))|\\cite|《[^》\n]{1,40}》|[αβγδεζηθλμρστφψω]|"
    r"(?:表|图|式)\s*[一二三四五六七八九十\d]|"
    r"第[一二三四五六七八九十百千\d]+[条章节款项号卷期页]|"
    r"(?:对照组|实验组|处理组|回归系数|回归模型|显著性|标准误|样本量|受访者|访谈|问卷|判例|判决|法条|条款|史料|典籍|年鉴|公报|数据集|消融|基线|准确率|误差|方差|公式|方程|定理|引理|推论|假说)"
)
ANCHOR_EN_TOKEN_RE = re.compile(r"(?<![A-Za-z\\])[A-Za-z]{2,}(?![A-Za-z])")
ABSTRACT_LIGHT_VERB_RE = re.compile(
    r"(?:进行|开展|加以|予以)(?:了)?[^，,。；;！？\n以并为将把对]{0,9}?"
    r"(?:分析|研究|探讨|考察|检验|评估|梳理|剖析|探索|讨论|验证|测算|识别|规制|改造)"
    r"|实现(?:了)?[^，,。；;！？\n以并为将把对]{0,9}?"
    r"(?:提升|提高|改善|优化|增长|转变|跃升|突破)"
    r"|(?:起到|发挥|产生)(?:了[^，,。；;！？\n以并为将把对]{0,9}?|[^，,。；;！？\n以并为将把对]{1,9}?)(?:作用|影响|效应)"
    r"|(?:提供|作出)(?:了)?[^，,。；;！？\n以并为将把对]{0,9}?"
    r"(?:支撑|贡献)"
)
INLINE_NON_PROSE_LEN_RE = re.compile(
    r"\$[^$\n]{1,160}\$|\\\([^\n]{1,160}\\\)|\\(?:cite|ref|eqref|label|url)[a-z*]*\{[^{}\n]*\}"
    r"|https?://[^\s<>，。；：！？、“”‘’（）【】\u4e00-\u9fff]+"
)
ACADEMIC_CLICHE_HEADING_ATOM = (
    r"(?:提高(?:政治)?站位|提高思想认识|统一思想认识|强化组织领导|加强组织领导|周密部署|"
    r"压实(?:工作|主体)?责任|强化(?:担当作为|责任担当|保障措施|宣传引导|统筹协调|督促检查)|"
    r"加强制度建设|完善制度建设|健全制度体系|完善保障机制|健全保障机制|强化保障机制|"
    r"优化体制机制|创新工作机制|完善政策体系|加强人才培养|提升治理能力|推动高质量发展|"
    r"突出重点|精准施策|多措并举|综合施策|狠抓(?:工作)?落实|营造良好氛围)"
)
ACADEMIC_CLICHE_HEADING_RE = re.compile(
    rf"^\s*(?:#{{1,6}}\s+)?(?:[一二三四五六七八九十]+[、.．]\s*|[（(][一二三四五六七八九十\d]+[)）]\s*|\d+(?:\.\d+){{0,2}}\s+)?"
    rf"{ACADEMIC_CLICHE_HEADING_ATOM}(?:[，,、与和及]{ACADEMIC_CLICHE_HEADING_ATOM}){{1,2}}\s*$"
)
BOOK_REPORT_AUTHOR_LEAD_RE = re.compile(
    r"^(?:[\u4e00-\u9fff]{2,4}(?:[、与和][\u4e00-\u9fff]{2,4}|等)?|[A-Z][A-Za-z\-]{1,20}(?:\s+(?:et\s+al\.|and\s+[A-Z][A-Za-z\-]{1,20}|与\s*[A-Z][A-Za-z\-]{1,20}))?)"
    r"[ \t]*(?:[（(](?:19|20)\d{2}[a-z]?[）)]|[\[［]\d{1,3}(?:[-–,，]\d{1,3}){0,3}[\]］])"
    r"[^。！？；\n]{0,28}?(?:指出|认为|发现|提出|表明|证实|研究发现|研究表明|研究认为)"
)
BOOK_REPORT_CONTRAST_RE = re.compile(
    r"(?:然而|但是|不过|相比之下|与之相反|与之不同|不同于|相反|尽管如此|虽然|而|则|分歧|争论|争议|一致|印证|呼应|反驳|修正)"
)


def _has_concrete_anchor(text: str) -> bool:
    if CONCRETE_ANCHOR_RE.search(text):
        return True
    for m in ANCHOR_EN_TOKEN_RE.finditer(text):
        if m.group(0).upper() not in GENERIC_ANCHOR_ACRONYMS:
            return True
    return False


def _is_block_boundary(stripped: str) -> bool:
    if not stripped:
        return False
    if LIST_OR_HEADING.match(stripped) or stripped.startswith(("|", ">")) or KEYWORDS_LINE_RE.match(stripped):
        return True
    if stripped.startswith("\\") and re.match(r"^\\(?:chapter|(?:sub){0,2}section)\*?\{", stripped):
        return True
    if (
        len(stripped) <= 52
        and not stripped.endswith(("。", "！", "？", "；", "，", "：", ":"))
        and "，" not in re.sub(r"[（(][^）()]*[）)]", "", stripped)
        and SHORT_HEADING_OR_CAPTION_RE.match(stripped)
    ):
        return True
    return False


def _heading_level(raw_stripped: str) -> int | None:
    """Estimate heading depth (1=highest) for section-hierarchy tracking; returns None for tables/quotes/lists/captions."""
    if not raw_stripped or raw_stripped.startswith(("|", ">")) or KEYWORDS_LINE_RE.match(raw_stripped):
        return None
    if re.match(r"^(?:\*\*|__)?(?:表|图|Table|Fig\.?)\s*\d", raw_stripped):
        return None
    if re.match(r"^(?:[-*+•]\s+|\d+[.)]\s+)", raw_stripped):
        return None
    hm = re.match(r"^(#{1,6})\s+", raw_stripped)
    if hm:
        return len(hm.group(1))
    lm = re.match(r"^\\(chapter|(?:sub){0,2}section)\*?\{", raw_stripped)
    if lm:
        return {"chapter": 1, "section": 2, "subsection": 3, "subsubsection": 4}[lm.group(1)]
    clean = re.sub(r"^(?:\*\*|__)|(?:\*\*|__)$", "", raw_stripped).strip()
    if re.match(r"^第[一二三四五六七八九十百\d]+[章节部分]", clean):
        return 1
    if re.match(r"^(?:[一二三四五六七八九十]+[、.．]|(?:0|[1-9]|1\d)\s+[\u4e00-\u9fff])", clean):
        return 2
    dm = re.match(r"^[1-9]\d*((?:\.\d+){1,3})(?:\s|[\u4e00-\u9fffA-Za-z“（(])", clean)
    if dm:
        return 2 + dm.group(1).count(".")
    if re.match(r"^[（(][一二三四五六七八九十]+[)）]", clean):
        return 3
    if re.match(r"^[（(]\d+[)）]", clean):
        return 4
    if len(clean) <= 24 and SHORT_HEADING_OR_CAPTION_RE.match(raw_stripped):
        return 2
    return None


def block_protected_lines(lines: list[str]) -> list[bool]:
    """Identify lines wholly occupied by block-level non-prose (references, code fences, LaTeX envs, display math)."""
    flags = [False] * len(lines)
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
            flags[line_index] = True
            continue
        if stripped.startswith(("```", "~~~")):
            flags[line_index] = True
            in_fence = not in_fence
            continue
        if in_fence:
            flags[line_index] = True
            continue
        env_mask = [False] * len(line)
        position = 0
        for environment in LATEX_ENVIRONMENT.finditer(line):
            action = environment.group("action")
            name = environment.group("name")
            if latex_environments:
                mark(env_mask, position, environment.end())
                if action == "end" and name == latex_environments[-1]:
                    latex_environments.pop()
                elif (
                    action == "begin"
                    and name in LATEX_PROTECTED_ENVIRONMENTS
                    and latex_environments[-1] not in LATEX_LITERAL_ENVIRONMENTS
                ):
                    latex_environments.append(name)
            else:
                mark(env_mask, environment.start(), environment.end())
                if action == "begin" and name in LATEX_PROTECTED_ENVIRONMENTS:
                    latex_environments.append(name)
            position = environment.end()
        if latex_environments:
            mark(env_mask, position, len(line))
        if env_mask and all(env_mask):
            flags[line_index] = True
            continue
        available = visible_line(line, env_mask)
        if in_display_math:
            flags[line_index] = True
            if "$$" in available:
                in_display_math = False
            continue
        if available.count("$$") % 2 == 1:
            if not available[: available.find("$$")].strip():
                flags[line_index] = True
            in_display_math = True
        elif "$$" in available:
            if not re.sub(r"\$\$[^$]*\$\$", "", available).strip():
                flags[line_index] = True
    return flags


def _split_cn_sentences(text: str) -> list[str]:
    """Split Chinese academic sentences outside brackets/parens, supporting '．' and STEM Chinese '.' periods."""
    sents: list[str] = []
    start = 0
    depth = 0
    n = len(text)
    for idx, ch in enumerate(text):
        if ch in "(（[［":
            depth += 1
        elif ch in ")）]］":
            depth = max(0, depth - 1)
        elif depth == 0:
            if ch in "。！？；":
                sents.append(text[start:idx])
                start = idx + 1
            elif ch == "．":
                # Avoid splitting fullwidth decimals (０．２８４) or single-letter initials (Ａ．Ｂ)
                prev_c = text[idx - 1] if idx > start else ""
                next_c = text[idx + 1] if idx + 1 < n else ""
                is_dec = bool(re.match(r"[0-9０-９]", prev_c) and re.match(r"[0-9０-９]", next_c))
                is_init = bool(re.match(r"[A-Za-zＡ-Ｚａ-ｚ]", prev_c) and re.match(r"[A-Za-zＡ-Ｚａ-ｚ]", next_c))
                if not is_dec and not is_init:
                    sents.append(text[start:idx])
                    start = idx + 1
            elif ch == ".":
                # Guard spaceless CJK + ".Net"/".js" tokens (ASCII letters only)
                if idx > start and idx + 1 < n and re.match(r"[\u4e00-\u9fff]", text[idx - 1]) and text[idx + 1].isascii() and text[idx + 1].isalpha():
                    continue
                prev = idx - 1
                crossed_mask = False
                while prev >= start and text[prev] in " \t\n":
                    if text[prev] == "\n":
                        crossed_mask = True
                    prev -= 1
                nxt_raw = text[idx + 1 : idx + 8]
                nxt = nxt_raw.lstrip(" \t")
                if crossed_mask:
                    if (
                        not nxt_raw
                        or (nxt_raw[0].isspace() and (not nxt or re.match(r"[\u4e00-\u9fff“\"（(\[［□\n]|[A-Z][a-z]|[A-Z]{2,}(?![a-z])", nxt)))
                        or re.match(r"[\u4e00-\u9fff“\"（(\[［□\n]", nxt_raw)
                    ):
                        sents.append(text[start:idx])
                        start = idx + 1
                elif prev >= start:
                    prev_ch = text[prev]
                    if re.match(r"[\u4e00-\u9fff）)”」』\]\}%％□]", prev_ch):
                        if not nxt or re.match(r"[\u4e00-\u9fff“\"（(\[［□\n]|[A-Z][a-z]|[A-Z]{2,}(?![a-z])", nxt):
                            sents.append(text[start:idx])
                            start = idx + 1
                    elif prev_ch.isalnum() and (not nxt or re.match(r"[\u4e00-\u9fff□\n]", nxt)):
                        tail_word = re.search(r"(?:e\.g|i\.e|[A-Za-z]+)$", text[start : prev + 1], re.IGNORECASE)
                        if not (
                            tail_word
                            and tail_word.group(0).lower()
                            in {"fig", "tab", "eq", "ref", "vs", "al", "no", "vol", "dr", "mr", "ms", "e.g", "i.e", "etc"}
                        ):
                            sents.append(text[start:idx])
                            start = idx + 1
    if start < n:
        sents.append(text[start:])
    return sents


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
        if _is_block_boundary(stripped):
            flush()
            section += 1
            continue
        if not current:
            start_line = line_index
        # Preserve leading/trailing '\n' mask sentinels so masked quotes/formulas never shift mid-sentence tokens to '^'.
        current.append(line.strip(" \t\u3000\r"))
    flush()
    return blocks


def aligned_paragraph_blocks(
    lines: list[str],
    visible: list[str],
    masks: list[list[bool]] | None,
    line_limit: int,
    block_protected: list[bool] | None = None,
) -> list[tuple[int, str, str, int, bool]]:
    """Collect aligned (start_line, vis_text, raw_text, section, in_policy_exempt) without leaking protected blocks."""
    if block_protected is None:
        block_protected = block_protected_lines(lines)
    blocks: list[tuple[int, str, str, int, bool]] = []
    vis_cur: list[str] = []
    raw_cur: list[str] = []
    start_line = 1
    section = 0
    policy_exempt_level: int | None = None

    def flush() -> None:
        nonlocal vis_cur, raw_cur
        if vis_cur:
            blocks.append((start_line, "".join(vis_cur), "".join(raw_cur), section, policy_exempt_level is not None))
            vis_cur = []
            raw_cur = []

    for idx in range(min(line_limit, len(lines), len(visible))):
        raw_line = lines[idx]
        vis_line = visible[idx]
        vis_stripped = vis_line.strip()
        raw_stripped = raw_line.strip()
        is_block_prot = bool(idx < len(block_protected) and block_protected[idx])

        if is_block_prot:
            flush()
            if raw_stripped:
                section += 1
            continue
        if not raw_stripped:
            flush()
            continue
        if _is_block_boundary(raw_stripped) or (vis_stripped and _is_block_boundary(vis_stripped)):
            flush()
            lvl = _heading_level(raw_stripped)
            if lvl is not None:
                if POLICY_EXEMPT_HEADING_RE.search(raw_stripped):
                    if policy_exempt_level is None or lvl <= policy_exempt_level:
                        policy_exempt_level = lvl
                elif policy_exempt_level is not None and lvl <= policy_exempt_level:
                    policy_exempt_level = None
            section += 1
            continue
        if not vis_cur:
            start_line = idx + 1
        vis_cur.append(vis_line.strip(" \t\u3000\r"))
        if raw_cur and raw_cur[-1][-1:].isascii() and raw_cur[-1][-1:].isalnum() and raw_stripped[:1].isascii() and raw_stripped[:1].isalnum():
            raw_cur.append(" " + raw_stripped)
        else:
            raw_cur.append(raw_stripped)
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
    masks: list[list[bool]] | None = None,
) -> list[Finding]:
    findings: list[Finding] = []
    block_prot = block_protected_lines(lines)
    aligned = aligned_paragraph_blocks(lines, visible, masks, line_limit, block_prot)
    blocks = [(ln, vtxt, sec) for ln, vtxt, _, sec, _ in aligned]

    starts: dict[str, list[int]] = {}
    for line_no, text, _ in blocks:
        if text.lower().startswith(("www.", "http://", "https://", "doi:")):
            continue
        if len(re.findall(r"[\u4e00-\u9fff]", text)) < 15:
            continue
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

    # Detect >=3 consecutive paragraphs using parallel dimension frames (e.g. "在制度层面， / 在技术层面， / 在组织层面，")
    for label, dim_regex in DIMENSION_STARTER_PATTERNS:
        streak: list[int] = []
        for line_no, text, _ in blocks:
            cleaned = text.lstrip(" \t\u3000")
            if dim_regex.match(cleaned):
                streak.append(line_no)
            else:
                if len(streak) >= 3:
                    findings.append(
                        Finding(
                            path=path_label,
                            line=streak[0],
                            column=1,
                            severity="low",
                            category="structure-review",
                            pattern_id="parallel-dimension-starters",
                            match=label,
                            count=len(streak),
                            excerpt=lines[streak[0] - 1].strip()[:56],
                            advice=(
                                f"连续 {len(streak)} 段以“{label}”平行排比展开；"
                                "真实论文宜按内在因果链或机制递进衔接，避免八股式分维度平铺。"
                            ),
                        )
                    )
                streak = []
        if len(streak) >= 3:
            findings.append(
                Finding(
                    path=path_label,
                    line=streak[0],
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="parallel-dimension-starters",
                    match=label,
                    count=len(streak),
                    excerpt=lines[streak[0] - 1].strip()[:56],
                    advice=(
                        f"连续 {len(streak)} 段以“{label}”平行排比展开；"
                        "真实论文宜按内在因果链或机制递进衔接，避免八股式分维度平铺。"
                    ),
                )
            )

    # Detect >=3 consecutive symmetric dual-phrase colon/dash subheadings ("XX与YY：ZZ的WW")
    heading_streak: list[tuple[int, str]] = []
    for idx, raw_line in enumerate(lines[:line_limit], start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.endswith(("。", "；", "，")):
            continue
        hm = SUBHEADING_LINE_RE.match(stripped)
        if not hm:
            continue
        title_body = re.sub(r"\s+", "", hm.group(1))
        if SYMMETRIC_COLON_HEADING_RE.match(title_body):
            heading_streak.append((idx, stripped))
        else:
            if len(heading_streak) >= 3:
                first_ln, first_ht = heading_streak[0]
                findings.append(
                    Finding(
                        path=path_label,
                        line=first_ln,
                        column=1,
                        severity="low",
                        category="structure-review",
                        pattern_id="symmetric-colon-headings",
                        match=first_ht[:40],
                        count=len(heading_streak),
                        excerpt=first_ht[:56],
                        advice=(
                            f"连续 {len(heading_streak)} 个小标题套用“X与Y：Z的W”双截棍对仗句式；"
                            "真实论文标题宜直指具体研究命题或核心发现，长短随内容自然变化。"
                        ),
                    )
                )
            heading_streak = []
    if len(heading_streak) >= 3:
        first_ln, first_ht = heading_streak[0]
        findings.append(
            Finding(
                path=path_label,
                line=first_ln,
                column=1,
                severity="low",
                category="structure-review",
                pattern_id="symmetric-colon-headings",
                match=first_ht[:40],
                count=len(heading_streak),
                excerpt=first_ht[:56],
                advice=(
                    f"连续 {len(heading_streak)} 个小标题套用“X与Y：Z的W”双截棍对仗句式；"
                    "真实论文标题宜直指具体研究命题或核心发现，长短随内容自然变化。"
                ),
            )
        )

    # Detect >=3 consecutive bullet-prosing blocks ("(1) 四字标签：解释..." / "- **标签**：解释...")
    # Exempt legitimate structured lists (marginal contributions, hypotheses, variable definitions, goals/requirements).
    def _bullet_context_exempt(first_line_no: int) -> bool:
        for back in range(1, 5):
            prev_idx = first_line_no - 1 - back
            if prev_idx < 0:
                break
            prev_line = lines[prev_idx].strip()
            if not prev_line:
                continue
            if LEGIT_LIST_CONTEXT_RE.search(prev_line):
                return True
            if len(prev_line) > 80:
                break
        return False

    bullet_streak: list[int] = []
    for idx, vis_line in enumerate(visible[:line_limit], start=1):
        stripped = vis_line.strip()
        if not stripped:
            continue
        if COLON_LABEL_LINE_RE.match(stripped):
            bullet_streak.append(idx)
        else:
            if len(bullet_streak) >= 3 and not _bullet_context_exempt(bullet_streak[0]):
                findings.append(
                    Finding(
                        path=path_label,
                        line=bullet_streak[0],
                        column=1,
                        severity="low",
                        category="structure-review",
                        pattern_id="numbered-colon-bullet-prose",
                        match=lines[bullet_streak[0] - 1].strip()[:24],
                        count=len(bullet_streak),
                        excerpt=lines[bullet_streak[0] - 1].strip()[:56],
                        advice=(
                            f"连续 {len(bullet_streak)} 项采用“编号/小标签+冒号+短段”词条式罗列；"
                            "除引言贡献、变量定义、假说或算法步骤外，核心分析宜改写为连贯论证散文。"
                        ),
                    )
                )
            bullet_streak = []
    if len(bullet_streak) >= 3 and not _bullet_context_exempt(bullet_streak[0]):
        findings.append(
            Finding(
                path=path_label,
                line=bullet_streak[0],
                column=1,
                severity="low",
                category="structure-review",
                pattern_id="numbered-colon-bullet-prose",
                match=lines[bullet_streak[0] - 1].strip()[:24],
                count=len(bullet_streak),
                excerpt=lines[bullet_streak[0] - 1].strip()[:56],
                advice=(
                    f"连续 {len(bullet_streak)} 项采用“编号/小标签+冒号+短段”词条式罗列；"
                    "除引言贡献、变量定义、假说或算法步骤外，核心分析宜改写为连贯论证散文。"
                ),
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
        for sentence in _split_cn_sentences(text):
            compact_sent = re.sub(r"\s+", "", sentence)
            length = len(compact_sent)
            if not (12 <= length <= 120):
                continue
            cn_count = len(re.findall(r"[\u4e00-\u9fff]", compact_sent))
            digit_count = sum(1 for ch in compact_sent if ch.isdigit())
            if cn_count < 8 or digit_count > length * 0.35:
                continue
            sentences.append((line_no, length))
    uniform_rhythm_line: int | None = None
    for start in range(0, max(0, len(sentences) - 5)):
        window = sentences[start : start + 6]
        lengths = [length for _, length in window]
        mean = sum(lengths) / len(lengths)
        variance = sum((length - mean) ** 2 for length in lengths) / len(lengths)
        coefficient = math.sqrt(variance) / mean if mean else 1.0
        if 20 <= mean <= 80 and coefficient <= 0.08:
            line_no = window[0][0]
            uniform_rhythm_line = line_no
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

    # Calibrated on 76 flagship Chinese core journals (100% incl. STEM '.' journals) + 1,117 real sections:
    # 1. Global sentence-length burstiness (raw prose excl. inline LaTeX/URLs/footnotes; 0/76 full, 0.14% short sections).
    burst_sents: list[tuple[int, int]] = []
    sub_paras: list[tuple[int, int]] = []
    for line_no, _, raw_text, _, _ in aligned:
        if FOOTNOTE_BLOCK_RE.match(raw_text):
            continue
        clean_raw = INLINE_NON_PROSE_LEN_RE.sub("□", raw_text)
        raw_cn = len(re.findall(r"[\u4e00-\u9fff]", clean_raw))
        if raw_cn >= 70:
            sub_paras.append((line_no, raw_cn))
        for raw_sent in _split_cn_sentences(clean_raw):
            compact_sent = re.sub(r"\s+", "", raw_sent)
            sl = len(compact_sent)
            if not (10 <= sl <= 150):
                continue
            cn_count = len(re.findall(r"[\u4e00-\u9fff]", compact_sent))
            digit_count = sum(1 for ch in compact_sent if ch.isdigit())
            if cn_count < 8 or digit_count > sl * 0.35:
                continue
            burst_sents.append((line_no, sl))

    if len(burst_sents) >= 18:
        all_sent_lens = [length for _, length in burst_sents]
        s_mean = sum(all_sent_lens) / len(all_sent_lens)
        s_cv = (
            math.sqrt(sum((x - s_mean) ** 2 for x in all_sent_lens) / len(all_sent_lens)) / s_mean
            if s_mean
            else 1.0
        )
        if s_cv < 0.26:
            first_line = burst_sents[0][0]
            if uniform_rhythm_line == first_line:
                findings = [f for f in findings if not (f.pattern_id == "uniform-sentence-rhythm" and f.line == first_line)]
            findings.append(
                Finding(
                    path=path_label,
                    line=first_line,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="low-sentence-burstiness",
                    match=f"CV={s_cv:.2f} (n={len(burst_sents)})",
                    count=len(burst_sents),
                    excerpt=lines[first_line - 1].strip()[:56],
                    advice=(
                        f"句长分布偏平齐（CV={s_cv:.2f}，真实核心期刊整篇 P10 约 0.44、单节 P01 约 0.29）；"
                        "可随论证任务自然拉开长短句伸缩，不刻意等长也不硬拆无实质信息的短评点句。"
                    ),
                )
            )

    # 2. Paragraph-length uniformity: tiered global check (5-6 paras < 0.10, >=7 paras < 0.16) + 7-para sliding window (< 0.085).
    para_uniform_flagged = False
    if len(sub_paras) >= 5:
        p_lens = [length for _, length in sub_paras]
        p_mean = sum(p_lens) / len(p_lens)
        p_cv = (
            math.sqrt(sum((x - p_mean) ** 2 for x in p_lens) / len(p_lens)) / p_mean
            if p_mean
            else 1.0
        )
        if (5 <= len(sub_paras) <= 6 and p_mean >= 110 and p_cv < 0.10) or (
            len(sub_paras) >= 7 and p_mean >= 100 and p_cv < 0.16
        ):
            para_uniform_flagged = True
            first_line = sub_paras[0][0]
            findings.append(
                Finding(
                    path=path_label,
                    line=first_line,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="uniform-paragraph-length",
                    match=f"CV={p_cv:.2f} (n={len(sub_paras)})",
                    count=len(sub_paras),
                    excerpt=lines[first_line - 1].strip()[:56],
                    advice=(
                        f"实质段落字数过于均等（CV={p_cv:.2f}，真实核心期刊整篇 P10 约 0.42）；"
                        "可按论证权重拉开长短段起伏，避免均匀“豆腐块”节奏。"
                    ),
                )
            )
    if not para_uniform_flagged and len(sub_paras) >= 7:
        for w_start in range(len(sub_paras) - 6):
            w_slice = sub_paras[w_start : w_start + 7]
            w_lens = [length for _, length in w_slice]
            w_mean = sum(w_lens) / 7
            w_cv = math.sqrt(sum((x - w_mean) ** 2 for x in w_lens) / 7) / w_mean if w_mean else 1.0
            if w_mean >= 110 and w_cv < 0.085:
                first_line = w_slice[0][0]
                findings.append(
                    Finding(
                        path=path_label,
                        line=first_line,
                        column=1,
                        severity="low",
                        category="structure-review",
                        pattern_id="uniform-paragraph-length",
                        match=f"局部7段CV={w_cv:.2f}",
                        count=7,
                        excerpt=lines[first_line - 1].strip()[:56],
                        advice=(
                            f"自第 {first_line} 行起连续 7 个实质段字数高度均等（CV={w_cv:.2f}）；"
                            "可按论证权重拉开长短段起伏，避免局部“豆腐块”节奏。"
                        ),
                    )
                )
                break

    # 3. Non-ordinal rotating sentence-initial roadsign overload.
    # Catches 4-sentence AI blocks (topic sentence + 3/3 rotating roadsigns), >=5-sentence dense blocks,
    # and document/section-level >=32% non-ordinal roadsigns anchored to the densest hotspot paragraph.
    tot_sents = 0
    rot_rs_sents = 0
    densest_rs_line: int | None = None
    densest_rs_key: tuple[bool, float, int] = (False, 0.0, 0)
    para_rs_flagged = False
    for line_no, vis_text, raw_text, _, _ in aligned:
        if FOOTNOTE_BLOCK_RE.match(raw_text):
            continue
        # Leading '\n' mask sentinels are preserved by aligned_paragraph_blocks so masked spans block false '^' matches.
        para_sents = [
            s.lstrip(" \t\u3000")
            for s in _split_cn_sentences(vis_text)
            if len(re.findall(r"[\u4e00-\u9fff]", s)) >= 8
        ]
        if not para_sents:
            continue
        tot_sents += len(para_sents)
        rot_cnt = sum(1 for s in para_sents if ROTATING_ROADSIGN_RE.match(s))
        rot_rs_sents += rot_cnt
        if rot_cnt:
            cand_key = (rot_cnt >= 2, rot_cnt / len(para_sents), rot_cnt)
            if cand_key > densest_rs_key:
                densest_rs_key = cand_key
                densest_rs_line = line_no
        post_rot = sum(1 for s in para_sents[1:] if ROTATING_ROADSIGN_RE.match(s))
        if (len(para_sents) == 4 and post_rot == 3) or (
            len(para_sents) >= 5 and rot_cnt >= 4 and rot_cnt / len(para_sents) >= 0.67
        ):
            para_rs_flagged = True
            hit_cnt = max(rot_cnt, post_rot)
            findings.append(
                Finding(
                    path=path_label,
                    line=line_no,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="rotating-roadsign-overload",
                    match=f"{hit_cnt}/{len(para_sents)} 句带句首路标",
                    count=hit_cnt,
                    excerpt=lines[line_no - 1].strip()[:56],
                    advice="单段高频轮换句首显式过渡词；宜靠主语承接与概念复现实现“意合”衔接，删去多余路标词。",
                )
            )
    if (
        not para_rs_flagged
        and tot_sents >= 12
        and rot_rs_sents >= 5
        and densest_rs_line is not None
        and rot_rs_sents / tot_sents >= 0.32
    ):
        ratio = rot_rs_sents / tot_sents
        findings.append(
            Finding(
                path=path_label,
                line=densest_rs_line,
                column=1,
                severity="low",
                category="structure-review",
                pattern_id="rotating-roadsign-overload",
                match=f"{rot_rs_sents}/{tot_sents} ({ratio:.0%})",
                count=rot_rs_sents,
                excerpt=lines[densest_rs_line - 1].strip()[:56],
                advice=(
                    f"非序数句首显式过渡路标占比偏高（{ratio:.0%}，真实核心期刊中位约 6%–7%）；"
                    "可删去非必要句首连接词，改由主语承接与逻辑自然推进。"
                ),
            )
        )

    # 4. Consecutive anchor-free abstract long paragraphs (>= 3 paras >= 130 CJK & total >= 450 CJK within a section).
    # Resets on headings/tables/code/math section breaks and exempts policy/conclusion sections.
    anchor_streak: list[tuple[int, int]] = []
    prev_anchor_sec: int | None = None

    def flush_anchor_streak() -> None:
        nonlocal anchor_streak
        total_cn = sum(cn for _, cn in anchor_streak)
        if len(anchor_streak) >= 3 and total_cn >= 450:
            first_ln = anchor_streak[0][0]
            findings.append(
                Finding(
                    path=path_label,
                    line=first_ln,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="abstract-anchor-drought",
                    match=f"连续 {len(anchor_streak)} 段无实证锚点（共 {total_cn} 字）",
                    count=len(anchor_streak),
                    excerpt=lines[first_ln - 1].strip()[:56],
                    advice=(
                        f"连续 {len(anchor_streak)} 个段落（共 {total_cn} 字）未出现具体数据、引文、变量、判例或法条锚点；"
                        "实证、案例与工科章节宜补充本文专属锚点，纯理论或法理思辨段可按需保留。"
                    ),
                )
            )
        anchor_streak = []

    for line_no, _, raw_text, sec, in_policy_exempt in aligned:
        if FOOTNOTE_BLOCK_RE.match(raw_text):
            continue
        if in_policy_exempt:
            flush_anchor_streak()
            prev_anchor_sec = sec
            continue
        if prev_anchor_sec is not None and sec != prev_anchor_sec:
            flush_anchor_streak()
        prev_anchor_sec = sec
        cn_len = len(re.findall(r"[\u4e00-\u9fff]", raw_text))
        if cn_len < 60:
            continue
        if _has_concrete_anchor(raw_text):
            flush_anchor_streak()
        elif cn_len >= 130:
            anchor_streak.append((line_no, cn_len))
        # Empty 60-129 CJK transition paragraphs neither increment nor reset the streak.
    flush_anchor_streak()

    # 5. Abstract light-verb nominalization clustering (>= 4 in a single paragraph; report all offending paragraphs).
    for line_no, vis_text, raw_text, _, _ in aligned:
        if FOOTNOTE_BLOCK_RE.match(raw_text):
            continue
        lvs = ABSTRACT_LIGHT_VERB_RE.findall(vis_text)
        if len(lvs) >= 4:
            findings.append(
                Finding(
                    path=path_label,
                    line=line_no,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="light-verb-cluster",
                    match="、".join(lvs[:4]),
                    count=len(lvs),
                    excerpt=lines[line_no - 1].strip()[:56],
                    advice=f"单段密集出现 {len(lvs)} 处轻动词虚化结构（如“进行了…分析/实现了…提升/发挥了…作用”）；可改回实义动词直陈。",
                )
            )

    # 6. Hollow academic cliche headings lacking concrete research/policy subjects (0/76 on flagship papers).
    for idx in range(min(line_limit, len(lines))):
        if block_prot[idx]:
            continue
        raw_s = lines[idx].strip()
        if raw_s and ACADEMIC_CLICHE_HEADING_RE.match(raw_s):
            findings.append(
                Finding(
                    path=path_label,
                    line=idx + 1,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="academic-cliche-heading",
                    match=raw_s[:40],
                    count=1,
                    excerpt=raw_s[:56],
                    advice="该小标题为不含具体研究或政策实词的万能套话帽；宜改为指向具体主体、机制或发现的学术化标题。",
                )
            )

    # 7. Book-report literature listing (>= 4 consecutive author-lead sentences or >= 3 consecutive author-lead paragraphs without synthesis/contrast; 0/76 on flagship papers).
    br_para_streak: list[int] = []
    for line_no, _, raw_text, _, _ in aligned:
        if FOOTNOTE_BLOCK_RE.match(raw_text):
            br_para_streak = []
            continue
        sents = [s.strip() for s in _split_cn_sentences(raw_text) if len(re.findall(r"[\u4e00-\u9fff]", s)) >= 8]
        s_streak = 0
        max_s_streak = 0
        for sent in sents:
            if BOOK_REPORT_AUTHOR_LEAD_RE.match(sent) and not BOOK_REPORT_CONTRAST_RE.search(sent[:25]):
                s_streak += 1
                if s_streak > max_s_streak:
                    max_s_streak = s_streak
            else:
                s_streak = 0
        if max_s_streak >= 4:
            findings.append(
                Finding(
                    path=path_label,
                    line=line_no,
                    column=1,
                    severity="low",
                    category="structure-review",
                    pattern_id="book-report-review",
                    match=f"段内连续 {max_s_streak} 句按“作者(年份)指出/认为”罗列",
                    count=max_s_streak,
                    excerpt=lines[line_no - 1].strip()[:56],
                    advice="文献述评连续多句机械按“某学者指出/认为”报菜名；宜按理论脉络、争论焦点或机制分歧横向归类对话。",
                )
            )
        if sents and BOOK_REPORT_AUTHOR_LEAD_RE.match(sents[0]) and not BOOK_REPORT_CONTRAST_RE.search(raw_text[:40]):
            br_para_streak.append(line_no)
        else:
            if len(br_para_streak) >= 3:
                first_ln = br_para_streak[0]
                findings.append(
                    Finding(
                        path=path_label,
                        line=first_ln,
                        column=1,
                        severity="low",
                        category="structure-review",
                        pattern_id="book-report-review",
                        match=f"连续 {len(br_para_streak)} 段以“作者(年份)指出/认为”起段",
                        count=len(br_para_streak),
                        excerpt=lines[first_ln - 1].strip()[:56],
                        advice="连续多段机械以单篇文献观点起段（报菜名式综述）；宜先立主题分歧或分析维度，再横向对照文献。",
                    )
                )
            br_para_streak = []
    if len(br_para_streak) >= 3:
        first_ln = br_para_streak[0]
        findings.append(
            Finding(
                path=path_label,
                line=first_ln,
                column=1,
                severity="low",
                category="structure-review",
                pattern_id="book-report-review",
                match=f"连续 {len(br_para_streak)} 段以“作者(年份)指出/认为”起段",
                count=len(br_para_streak),
                excerpt=lines[first_ln - 1].strip()[:56],
                advice="连续多段机械以单篇文献观点起段（报菜名式综述）；宜先立主题分歧或分析维度，再横向对照文献。",
            )
        )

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
    "待核事项",
    "待核验事项",
    "待补证提示",
    "待补证事项",
    "待补证说明",
    "核补说明",
    "编校说明",
    "后续核引",
    "素材说明",
    "素材摘录说明",
    "修订说明",
    "风险提醒",
    "核验提示",
    "写作说明",
    "材料缺口",
)
EXTERNAL_NOTE_PREFIX = re.compile(
    r"^(?:#{1,6}\s*|[一二三四五六七八九十]+、|\d+[.、．]|第[一二三四五六七八九十百\d]+[章节部分]|[（(][一二三四五六七八九十\d]+[)）])\s*"
)
EXTERNAL_NOTE_BOUNDARY = "：:，,。（()）【】 \t"
MARKDOWN_EMPH_RE = re.compile(r"(?:\*\*|__)(.+?)(?:\*\*|__)")


def unexpected_external_note_findings(
    path_label: str,
    visible: list[str],
    delivery_mode: str,
    line_limit: int,
) -> list[Finding]:
    """Flag production-note headings inside a final body delivered without them."""
    if delivery_mode not in ("body-only", "body-with-suggestions"):
        return []
    findings: list[Finding] = []
    scan_text = "\n".join(visible[:line_limit])
    if delivery_mode == "body-only":
        for m in TRAILING_EDITORIAL_NOTE_RE.finditer(scan_text):
            ln = scan_text.count("\n", 0, m.start()) + 1
            snippet = m.group(0).replace("\n", " ").strip()[:56]
            findings.append(
                Finding(
                    path=path_label,
                    line=ln,
                    column=1,
                    severity="high",
                    category="production-residue",
                    pattern_id="trailing-editorial-note",
                    match=snippet,
                    count=1,
                    excerpt=snippet,
                    advice="只交正文的终稿不应在分隔线后附带“注/说明/待核事项/待补证提示”等编校旁白，请移出正文。",
                )
            )
            break
    for line_index, line in enumerate(visible[:line_limit]):
        stripped = line.strip()
        if not stripped:
            continue
        unwrapped = MARKDOWN_EMPH_RE.sub(r"\1", stripped)
        remainder = EXTERNAL_NOTE_PREFIX.sub("", unwrapped, count=1).strip()
        remainder = re.sub(r"^[（(][一二三四五六七八九十\d]+[)）]\s*", "", remainder)
        for title in EXTERNAL_NOTE_TITLES:
            if not remainder.startswith(title):
                continue
            tail = remainder[len(title) :].strip()
            if tail and tail[0] not in EXTERNAL_NOTE_BOUNDARY:
                continue
            findings.append(
                Finding(
                    path=path_label,
                    line=line_index + 1,
                    column=1,
                    severity="high",
                    category="production-residue",
                    pattern_id="unexpected-external-note",
                    match=stripped[:56],
                    count=1,
                    excerpt=stripped[:56],
                    advice="只交付正文的终稿不应附带待确认、待核事项、待补证提示或编校说明；移出正文或并入正文后建议。",
                )
            )
            return findings
    return findings


DEFENSIVE_META_DISCLAIMER_RE = re.compile(
    r"(?:"
    r"(?:这是|此系|仅系|仅为|属于)[^。！？；\n]{0,12}(?:选样|抽样|样本选取|变量选取)理由[，,、；]?(?:而?不|并?非)[^。！？\n]{1,16}(?:研究发现|实证发现|研究结论|实证结论)"
    r"|(?:并非|不是)对[^。！？，,\n]{2,18}的(?:因果|统计|净效应|置换效应)?识别"
    r"|(?:是|系|属于)[^。！？，,\n]{0,18}待检验假说[，,、；]?(?:而?不|并?非)[^。！？\n]{1,18}(?:已获?验证|实证结论|研究结论|定论)"
    r"|本文(?:将这一|对这一)[^。！？，,\n]{1,16}(?:定位|表述|提法)概括为[^。！？\n]{1,30}(?:而非|不是)"
    r"|该(?:定义|概念|分类|框架|观点)并非本研究提出"
    r"|不(?:属于|纳入)本文(?:的)?报告范围"
    r"|(?:仅为|仅属|只是)描述性观察[，,；][^。！？\n]{0,20}(?:因果关系|统计显著性?)?尚(?:未|待)(?:验证|检验)"
    r"|上述(?:内容|分析|讨论)不涉及实证(?:结果|检验)"
    r"|(?:二者|两者)层次不同[，,；]?(?:在?统计上)?(?:也)?不能相互替代"
    r"|该(?:阈值|标准|指标)是本研究采用的界定规则"
    r"|并不构成本研究的核心问题"
    r"|回答上述问题需要专门的(?:理论分析|识别设计|实证检验)"
    r"|并非由[^。！？\n]{2,12}确定的实际"
    r"|(?:这一|该)判断属于(?:由)?前述(?:证据|分析)引出的推论"
    r")"
)
MONOTONIC_DEC_RE = re.compile(r"(?:逐年|连续|持续)(?:递减|下降|减少|回落|走低)")
MONOTONIC_INC_RE = re.compile(r"(?:逐年|连续|持续)(?:递增|上升|增加|攀升|走高)")
SERIES_ITEM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(万亿元|亿元|万元|%|％|万|亿|例|家|个|件|吨|元)")
ENUM_SERIES_RE = re.compile(
    r"(?:分年为|依次为|分别为|依次达到|分别达到|依次录得|分别录得|从\d{4}年到\d{4}年[^。！？；\n]{0,12})"
    r"((?:\s*\d+(?:\.\d+)?\s*(?:万亿元|亿元|万元|%|％|万|亿|例|家|个|件|吨|元)[、,，和与及]?){3,})"
)
YEAR_VAL_SERIES_RE = re.compile(
    r"(?:20\d{2}|19\d{2})\s*年[^。！？；\n]{0,16}?(\d+(?:\.\d+)?)\s*(万亿元|亿元|万元|%|％|万|亿|例|家|个|件|吨|元)"
)


def _strip_quotes_and_bib_for_overlap(text: str) -> str:
    body = re.split(r"\n(?:#{1,3}\s*)?(?:参考文献|References|注\s*释)\b", text, maxsplit=1)[0]
    body = re.sub(r"(?m)^[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]\s+.*$", "", body)
    body = re.sub(r"(?m)^\[\d+\]\s+.*$", "", body)
    body = re.sub(r"“[^”\n]{4,200}”", "", body)
    body = re.sub(r"《[^》\n]{2,80}》", "", body)
    return body


def source_overlap_findings(
    path_label: str,
    lines: list[str],
    line_limit: int,
    source_text: str,
    *,
    k: int = 13,
    span_threshold: int = 22,
    rate_threshold: float = 0.15,
) -> list[Finding]:
    """CNKI-style consecutive k-char CJK body overlap check against a reference/notes file."""
    ref_clean = _strip_quotes_and_bib_for_overlap(source_text)
    ref_cjk = "".join(re.findall(r"[\u4e00-\u9fff]", ref_clean))
    if len(ref_cjk) < k:
        return []
    ref_grams = {ref_cjk[i : i + k] for i in range(len(ref_cjk) - k + 1)}

    raw_body = "\n".join(lines[:line_limit])
    body_clean = _strip_quotes_and_bib_for_overlap(raw_body)
    cjk_chars: list[str] = []
    cjk_lines: list[int] = []
    for ln_no, raw_ln in enumerate(body_clean.split("\n"), 1):
        for ch in raw_ln:
            if "\u4e00" <= ch <= "\u9fff":
                cjk_chars.append(ch)
                cjk_lines.append(ln_no)
    if len(cjk_chars) < k:
        return []
    a = "".join(cjk_chars)
    cov = bytearray(len(a))
    for i in range(len(a) - k + 1):
        if a[i : i + k] in ref_grams:
            for j in range(i, i + k):
                cov[j] = 1

    findings: list[Finding] = []
    spans: list[tuple[int, int, str]] = []
    idx = 0
    while idx < len(a):
        if cov[idx]:
            end = idx
            while end < len(a) and cov[end]:
                end += 1
            spans.append((end - idx, cjk_lines[idx], a[idx:end]))
            idx = end
        else:
            idx += 1
    rate = sum(cov) / len(a)
    spans.sort(key=lambda x: x[0], reverse=True)
    if rate >= rate_threshold:
        top_ln = spans[0][1] if spans else 1
        top_len = spans[0][0] if spans else 0
        findings.append(
            Finding(
                path=path_label,
                line=top_ln,
                column=1,
                severity="medium",
                category="plagiarism-review",
                pattern_id="source-verbatim-overlap",
                match=f"13字重合率={rate*100:.1f}% (最长={top_len}字)",
                count=len(spans),
                excerpt=spans[0][2][:48] if spans else "",
                advice="非引语正文与来料/参考文本的连续 13 字重合率偏高；请重构主谓语序与分句结构，保留专名与数据但打破整句照搬。",
            )
        )
    reported = 0
    for length, ln_no, span_txt in spans:
        if length < span_threshold or reported >= 5:
            break
        findings.append(
            Finding(
                path=path_label,
                line=ln_no,
                column=1,
                severity="medium",
                category="plagiarism-review",
                pattern_id="source-verbatim-overlap",
                match=f"连续{length}字照搬: {span_txt[:28]}",
                count=length,
                excerpt=span_txt[:56],
                advice="该段存在较长非引语连续照搬片段；请改换句法与叙述视角进行学术化降重，并核对原意不失真。",
            )
        )
        reported += 1
    return findings


PHANTOM_TABLE_FIG_PTR_RE = re.compile(
    r"(?:(?:见|列于|汇总于|详见|参见|如)\s*(表|图)\s*([0-9０-９]+(?:[-—.][0-9０-９]+)?)(?:\s*所示)?)"
)
MD_SECTION_HEADING_RE = re.compile(r"(?m)^#{2,4}\s+[\u4e00-\u9fff\d一二三四五六七八九十]")


def phantom_table_or_figure_findings(path_label: str, lines: list[str], line_limit: int) -> list[Finding]:
    """Flag Markdown drafts that explicitly point to 表 N / 图 N without any matching table or caption."""
    body_lines = lines[:line_limit]
    full_body = "\n".join(body_lines)
    if not MD_SECTION_HEADING_RE.search(full_body):
        return []
    has_md_table = any(re.match(r"^\s*\|.+\|\s*$", ln) for ln in body_lines)
    captions: set[tuple[str, str]] = set()
    for ln in body_lines:
        norm = unicodedata.normalize("NFKC", ln)
        st = re.sub(r"^[#>*\s_]+", "", norm).strip()
        m = re.match(r"^(表|图)\s*(\d+(?:[-—.]\d+)?)(?:\s|$|[：:.\-—（(【\u4e00-\u9fff])", st)
        if m:
            captions.add((m.group(1), m.group(2)))
    findings: list[Finding] = []
    for idx, ln in enumerate(body_lines, 1):
        norm = unicodedata.normalize("NFKC", ln)
        if re.search(r"(?:另附|略|未附|原稿|原文|附表|附图|待补|见附件)", norm):
            continue
        for m in PHANTOM_TABLE_FIG_PTR_RE.finditer(norm):
            kind, num = m.group(1), m.group(2)
            if (kind, num) in captions:
                continue
            if kind == "表" and has_md_table:
                continue
            pre = norm[max(0, m.start() - 8) : m.start()]
            if re.search(r"(?:原|该|上述|文献|其|前述|附)", pre):
                continue
            findings.append(
                Finding(
                    path=path_label,
                    line=idx,
                    column=1,
                    severity="medium",
                    category="format",
                    pattern_id="phantom-table-or-figure-ref",
                    match=m.group(0),
                    count=1,
                    excerpt=ln.strip()[:56],
                    advice=f"纯文本成稿点名“{m.group(0)}”，但全文未实际呈现对应{kind}或题注；请补出完整 Markdown 表格，或删去未实存的图表回指（确系图片另附时显式注明“图略/另附”）。",
                )
            )
    return findings


def body_integrity_and_arithmetic_findings(
    path_label: str,
    lines: list[str],
    visible: list[str],
    line_limit: int,
    *,
    include_format: bool,
) -> list[Finding]:
    """Deterministic checks for stub bibliography, untraceable data footnotes, and inline arithmetic conflicts."""
    findings: list[Finding] = []
    full_text = "\n".join(lines)
    for m in STUB_BIBLIOGRAPHY_RE.finditer(full_text):
        ln = full_text.count("\n", 0, m.start()) + 1
        snippet = m.group(0).replace("\n", " ").strip()[:56]
        findings.append(
            Finding(
                path=path_label,
                line=ln,
                column=1,
                severity="medium",
                category="production-residue",
                pattern_id="stub-bibliography",
                match=snippet,
                count=1,
                excerpt=snippet,
                advice="正文不应保留“[1]-[N]（略）”等空壳参考文献栏；应补全已核实文献条目或在片段交付中省略参考文献标题。",
            )
        )
    for idx_ln, vis_ln in enumerate(visible[:line_limit], 1):
        for m in DEFENSIVE_META_DISCLAIMER_RE.finditer(vis_ln):
            snippet = m.group(0).strip()[:56]
            findings.append(
                Finding(
                    path=path_label,
                    line=idx_ln,
                    column=1,
                    severity="medium",
                    category="production-residue",
                    pattern_id="defensive-meta-disclaimer",
                    match=snippet,
                    count=1,
                    excerpt=lines[idx_ln - 1].strip()[:56],
                    advice="正文不应插入“这是选样理由，不是研究发现 / 并非已获验证的实证结论 / 该定义并非本研究提出”等自我审查式防御旁白；请通过克制学术动词与章节定位自然内化边界。",
                )
            )
    if not include_format:
        return findings
    body_text = "\n".join(visible[:line_limit])
    raw_body_text = "\n".join(lines[:line_limit])
    for m in BROKEN_ADJACENT_QUOTE_RE.finditer(raw_body_text):
        ln = raw_body_text.count("\n", 0, m.start()) + 1
        findings.append(
            Finding(
                path=path_label,
                line=ln,
                column=1,
                severity="high",
                category="punctuation",
                pattern_id="broken-adjacent-quote",
                match=m.group(0),
                count=1,
                excerpt=lines[ln - 1].strip()[:56],
                advice="检测到异常相邻反/正引号序列（如“，”“”），请核对全段中文引号配对栈是否多出或漏配引号。",
            )
        )
    # Check substantive literature-review / progress sections with zero citations
    cur_rev_head: tuple[int, str] | None = None
    cur_rev_buf: list[str] = []

    def _flush_rev() -> None:
        if cur_rev_head and cur_rev_buf:
            sec_txt = "\n".join(cur_rev_buf)
            cjk_n = sum(1 for ch in sec_txt if "\u4e00" <= ch <= "\u9fff")
            if cjk_n >= 450 and not SENTENCE_CITATION_RE.search(sec_txt):
                h_ln, h_txt = cur_rev_head
                findings.append(
                    Finding(
                        path=path_label,
                        line=h_ln,
                        column=1,
                        severity="medium",
                        category="evidence-review",
                        pattern_id="zero-citation-review-section",
                        match=h_txt[:40],
                        count=1,
                        excerpt=h_txt[:56],
                        advice=f"综述/研究进展类章节（约 {cjk_n} 字）全文零引文标记，请核对是否遗漏原素材文献标号或存在无出处断言。",
                    )
                )

    for idx_ln, raw_ln in enumerate(lines[:line_limit], 1):
        st = raw_ln.strip()
        if re.match(r"^(?:#{1,4}\s|[一二三四五六七八九十]+、|\d+(?:\.\d+)*\s+[\u4e00-\u9fff])", st) and len(st) <= 45:
            _flush_rev()
            cur_rev_head = (idx_ln, st) if REVIEW_PROGRESS_HEAD_RE.match(st) else None
            cur_rev_buf = []
        elif cur_rev_head:
            cur_rev_buf.append(st)
    _flush_rev()
    for m in UNTRACEABLE_DATA_SOURCE_RE.finditer(body_text):
        ln = body_text.count("\n", 0, m.start()) + 1
        findings.append(
            Finding(
                path=path_label,
                line=ln,
                column=1,
                severity="medium",
                category="format",
                pattern_id="untraceable-data-source",
                match=m.group(0).strip()[:56],
                count=1,
                excerpt=lines[ln - 1].strip()[:56],
                advice="数据或资料来源脚注须具名具体发布主体、数据库或文献出处，避免使用不可追溯的“相关权威发布/公开统计资料”。",
            )
        )
    for m in PAGE_SPAN_ARITH_RE.finditer(body_text):
        a, b, c = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if b >= a and (b - a + 1) != c:
            ln = body_text.count("\n", 0, m.start()) + 1
            findings.append(
                Finding(
                    path=path_label,
                    line=ln,
                    column=1,
                    severity="high",
                    category="format",
                    pattern_id="inline-arithmetic-mismatch",
                    match=m.group(0),
                    count=1,
                    excerpt=lines[ln - 1].strip()[:56],
                    advice=f"页码区间 {a}—{b} 对应总页数应为 {b - a + 1} 页而非 {c} 页，请核实原始刊期信息。",
                )
            )
    for m in FROM_TO_PCT_ARITH_RE.finditer(body_text):
        a, b, pct = float(m.group(1)), float(m.group(2)), float(m.group(3))
        if a > 0:
            exp = abs(b - a) / a * 100.0
            if abs(exp - pct) > 0.6:
                ln = body_text.count("\n", 0, m.start()) + 1
                findings.append(
                    Finding(
                        path=path_label,
                        line=ln,
                        column=1,
                        severity="high",
                        category="format",
                        pattern_id="inline-arithmetic-mismatch",
                        match=m.group(0)[:56],
                        count=1,
                        excerpt=lines[ln - 1].strip()[:56],
                        advice=f"由 {a:g} 变动至 {b:g} 的相对变动幅度约为 {exp:.1f}%，与括号内所写 {pct:g}% 不一致，请复算。",
                    )
                )
    for m in PP_DIFF_ARITH_RE.finditer(body_text):
        a, b, diff = float(m.group(1)), float(m.group(2)), float(m.group(3))
        exp = abs(a - b)
        if abs(exp - diff) > 0.15:
            ln = body_text.count("\n", 0, m.start()) + 1
            findings.append(
                Finding(
                    path=path_label,
                    line=ln,
                    column=1,
                    severity="high",
                    category="format",
                    pattern_id="inline-arithmetic-mismatch",
                    match=m.group(0)[:56],
                    count=1,
                    excerpt=lines[ln - 1].strip()[:56],
                    advice=f"{a:g}% 与 {b:g}% 的百分点差值应为 {exp:.2f} 个百分点，与所写 {diff:g} 个百分点不一致，请复算。",
                )
            )
    for m in BETA_SD_ARITH_RE.finditer(body_text):
        beta, sd, eff = float(m.group(1)), float(m.group(2)), float(m.group(3))
        exp = abs(beta * sd)
        if abs(exp - abs(eff)) > max(0.005, 0.03 * exp):
            ln = body_text.count("\n", 0, m.start()) + 1
            findings.append(
                Finding(
                    path=path_label,
                    line=ln,
                    column=1,
                    severity="high",
                    category="format",
                    pattern_id="inline-arithmetic-mismatch",
                    match=m.group(0)[:56],
                    count=1,
                    excerpt=lines[ln - 1].strip()[:56],
                    advice=f"系数 {beta:g} × 1 个标准差 {sd:g} 对应绝对变动约为 {exp:.4g}，与正文所写 {eff:g} 不符，请复算。",
                )
            )
    for m in PER_UNIT_COST_ARITH_RE.finditer(body_text):
        gain, tot_cost, unit_cost = float(m.group(1)), float(m.group(2)), float(m.group(3))
        if gain >= 1.3 and abs(tot_cost - unit_cost) < 0.05:
            ln = body_text.count("\n", 0, m.start()) + 1
            findings.append(
                Finding(
                    path=path_label,
                    line=ln,
                    column=1,
                    severity="high",
                    category="format",
                    pattern_id="inline-arithmetic-mismatch",
                    match=m.group(0)[:56],
                    count=1,
                    excerpt=lines[ln - 1].strip()[:56],
                    advice=f"提升 {gain:g} 个百分点对应总代价 {tot_cost:g}，折算每提升 1 个百分点应先除以 {gain:g}（约 {tot_cost/gain:.2f}），不应直接照抄总代价 {unit_cost:g}。",
                )
            )
    for m in JUDGMENT_TOTAL_CONFLICT_RE.finditer(body_text):
        ln = body_text.count("\n", 0, m.start()) + 1
        findings.append(
            Finding(
                path=path_label,
                line=ln,
                column=1,
                severity="high",
                category="format",
                pattern_id="total-vs-subset-term-conflict",
                match=m.group(0)[:56],
                count=1,
                excerpt=lines[ln - 1].strip()[:56],
                advice="包含调解或撤诉结案的案件总体不应统称为“判决总数/一审判决共 N 件”，请改称“涉案/受理一审案件共 N 件”。",
            )
        )
    for m in RATIO_CI_SCALE_MISMATCH_RE.finditer(body_text):
        ln = body_text.count("\n", 0, m.start()) + 1
        findings.append(
            Finding(
                path=path_label,
                line=ln,
                column=1,
                severity="medium",
                category="format",
                pattern_id="ratio-ci-scale-mismatch",
                match=m.group(0)[:56],
                count=1,
                excerpt=lines[ln - 1].strip()[:56],
                advice="将 HR/OR 换算为风险增幅百分比后不应直接紧挂未换算的比值尺度 95% CI；宜先报 HR/OR 原值配原 CI 或同步换算区间。",
            )
        )
    # Monotonic trend contradiction check (e.g. "3.2万亿元、4.9万亿元、2.8万亿元，逐年递减")
    for line_idx, vis_ln in enumerate(visible[:line_limit], 1):
        for sent in re.split(r"[。！？]+", vis_ln):
            is_dec = bool(MONOTONIC_DEC_RE.search(sent))
            is_inc = bool(MONOTONIC_INC_RE.search(sent))
            if is_dec == is_inc:
                continue
            series_list: list[list[float]] = []
            for sm in ENUM_SERIES_RE.finditer(sent):
                pairs = SERIES_ITEM_RE.findall(sm.group(1))
                if len(pairs) >= 3 and len({u for _, u in pairs}) == 1:
                    series_list.append([float(v) for v, _ in pairs])
            if not series_list:
                pairs = YEAR_VAL_SERIES_RE.findall(sent)
                if len(pairs) >= 3 and len({u for _, u in pairs}) == 1:
                    series_list.append([float(v) for v, _ in pairs])
            for vals in series_list:
                if is_dec and any(vals[i + 1] > vals[i] * 1.03 for i in range(len(vals) - 1)):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=line_idx,
                            column=1,
                            severity="medium",
                            category="format",
                            pattern_id="monotonic-trend-contradiction",
                            match=f"数值序列{vals}与“递减/下降”矛盾",
                            count=1,
                            excerpt=sent.strip()[:56],
                            advice="同句所列数值序列并非单调递减（存在明显上升段），请改为“先升后降”或据实描述各期变动。",
                        )
                    )
                    break
                if is_inc and any(vals[i + 1] < vals[i] * 0.97 for i in range(len(vals) - 1)):
                    findings.append(
                        Finding(
                            path=path_label,
                            line=line_idx,
                            column=1,
                            severity="medium",
                            category="format",
                            pattern_id="monotonic-trend-contradiction",
                            match=f"数值序列{vals}与“递增/上升”矛盾",
                            count=1,
                            excerpt=sent.strip()[:56],
                            advice="同句所列数值序列并非单调递增（存在明显回落段），请据实描述波动走势。",
                        )
                    )
                    break
    findings.extend(table_extrema_and_order_findings(path_label, lines, line_limit))
    findings.extend(phantom_table_or_figure_findings(path_label, lines, line_limit))
    return findings


def _parse_markdown_tables(lines: list[str]) -> list[tuple[list[str], list[list[str]]]]:
    tables: list[tuple[list[str], list[list[str]]]] = []
    idx = 0
    while idx < len(lines):
        if "|" in lines[idx] and idx + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}:?\s*\|", lines[idx + 1]):
            header = [c.strip() for c in lines[idx].strip().strip("|").split("|")]
            idx += 2
            rows: list[list[str]] = []
            while idx < len(lines) and "|" in lines[idx] and lines[idx].strip():
                cells = [c.strip() for c in lines[idx].strip().strip("|").split("|")]
                if len(cells) >= 2:
                    rows.append(cells)
                idx += 1
            if len(rows) >= 2:
                tables.append((header, rows))
        else:
            idx += 1
    return tables


def table_extrema_and_order_findings(path_label: str, lines: list[str], line_limit: int) -> list[Finding]:
    """Deterministically verify prose extrema (max/min) and pairwise comparisons against Markdown tables."""
    findings: list[Finding] = []
    tables = _parse_markdown_tables(lines[:line_limit])
    if not tables:
        return findings
    seen_keys: set[tuple[int, str]] = set()
    for header, rows in tables:
        parsed_rows: list[tuple[str, dict[int, float]]] = []
        for row in rows:
            raw_name = re.sub(r"[（(][^）)]*[）)]", "", row[0]).strip(" *`")
            if len(raw_name) < 2:
                continue
            vals: dict[int, float] = {}
            for ci in range(1, min(len(header), len(row))):
                m_num = re.search(r"(?<![A-Za-z0-9.])(-?\d+(?:\.\d+)?)", row[ci])
                if m_num:
                    vals[ci] = float(m_num.group(1))
            if vals:
                parsed_rows.append((raw_name, vals))
        if len(parsed_rows) < 2:
            continue
        all_row_text = " ".join(rn for rn, _ in parsed_rows)
        col_kws: dict[int, list[str]] = {}
        raw_col_tokens: dict[int, list[str]] = {}
        for ci in range(1, len(header)):
            toks = [
                k
                for k in re.findall(r"[\u4e00-\u9fff]{2,6}|[A-Za-z][A-Za-z0-9_+/\-]{2,10}", header[ci])
                if k not in ("均值", "单位", "对照", "样本", "指标", "标准差") and k not in all_row_text
            ]
            raw_col_tokens[ci] = toks
        # Keep only tokens unique to a single column so multi-column tables never cross-match metrics
        tok_freq: dict[str, int] = {}
        for toks in raw_col_tokens.values():
            for t in set(toks):
                tok_freq[t] = tok_freq.get(t, 0) + 1
        for ci, toks in raw_col_tokens.items():
            uniq = [t for t in toks if tok_freq.get(t, 0) == 1]
            if uniq:
                col_kws[ci] = uniq
        for ln_idx, raw_ln in enumerate(lines[:line_limit], 1):
            st = raw_ln.strip()
            if not st or (st.startswith("|") and "|" in st[1:]):
                continue
            for sent in re.split(r"[。！？]", st):
                if len(sent) < 8:
                    continue
                for rname, rvals in parsed_rows:
                    if rname not in sent:
                        continue
                    for ci, val in rvals.items():
                        kws = col_kws.get(ci) or []
                        if not kws or not any(kw in sent for kw in kws):
                            continue
                        col_all = [(rn, rv[ci]) for rn, rv in parsed_rows if ci in rv]
                        if len(col_all) < 3:
                            continue
                        m_max = re.search(
                            rf"{re.escape(rname)}([^，,；;]{{0,35}})(?:为|是|达)?[^，,；;]{{0,12}}(?:四[个种]?样品中|各[组种]?中|所有[^，,；;]{{0,6}}中|全表|其中)?(?:最大|最高)",
                            sent,
                        )
                        if m_max and any(kw in m_max.group(1) for kw in kws):
                            real_max = max(v for _, v in col_all)
                            if val < real_max - 1e-6 and (ln_idx, f"max:{rname}:{ci}") not in seen_keys:
                                seen_keys.add((ln_idx, f"max:{rname}:{ci}"))
                                findings.append(
                                    Finding(
                                        path=path_label,
                                        line=ln_idx,
                                        column=1,
                                        severity="high",
                                        category="format",
                                        pattern_id="table-extrema-or-order-conflict",
                                        match=m_max.group(0)[:56],
                                        count=1,
                                        excerpt=st[:56],
                                        advice=f"表中 {rname} 的“{header[ci]}”为 {val:g}，小于同列真实最大值 {real_max:g}，正文极值判断与表格矛盾。",
                                    )
                                )
                        m_min = re.search(
                            rf"{re.escape(rname)}([^，,；;]{{0,35}})(?:为|是|达)?[^，,；;]{{0,12}}(?:四[个种]?样品中|各[组种]?中|所有[^，,；;]{{0,6}}中|全表|其中)?(?:最小|最低)",
                            sent,
                        )
                        if m_min and any(kw in m_min.group(1) for kw in kws):
                            real_min = min(v for _, v in col_all)
                            if val > real_min + 1e-6 and (ln_idx, f"min:{rname}:{ci}") not in seen_keys:
                                seen_keys.add((ln_idx, f"min:{rname}:{ci}"))
                                findings.append(
                                    Finding(
                                        path=path_label,
                                        line=ln_idx,
                                        column=1,
                                        severity="high",
                                        category="format",
                                        pattern_id="table-extrema-or-order-conflict",
                                        match=m_min.group(0)[:56],
                                        count=1,
                                        excerpt=st[:56],
                                        advice=f"表中 {rname} 的“{header[ci]}”为 {val:g}，大于同列真实最小值 {real_min:g}，正文极值判断与表格矛盾。",
                                    )
                                )
                present = [(rn, rv) for rn, rv in parsed_rows if rn in sent]
                if len(present) >= 2:
                    for i1 in range(len(present)):
                        for i2 in range(len(present)):
                            if i1 == i2:
                                continue
                            r1, v1 = present[i1]
                            r2, v2 = present[i2]
                            for ci in set(v1) & set(v2):
                                kws = col_kws.get(ci) or []
                                for kw in kws:
                                    m_gt = re.search(
                                        rf"{re.escape(r1)}[^，,；;]{{0,18}}{re.escape(kw)}[^，,；;]{{0,14}}(?:显著)?(?:高于|大于)[^，,；;]{{0,12}}{re.escape(r2)}",
                                        sent,
                                    )
                                    if m_gt and v1[ci] < v2[ci] - 1e-6 and (ln_idx, f"gt:{r1}:{r2}:{ci}") not in seen_keys:
                                        seen_keys.add((ln_idx, f"gt:{r1}:{r2}:{ci}"))
                                        findings.append(
                                            Finding(
                                                path=path_label,
                                                line=ln_idx,
                                                column=1,
                                                severity="high",
                                                category="format",
                                                pattern_id="table-extrema-or-order-conflict",
                                                match=m_gt.group(0)[:56],
                                                count=1,
                                                excerpt=st[:56],
                                                advice=f"表中 {r1}（{v1[ci]:g}）低于 {r2}（{v2[ci]:g}），正文比较方向与表格相反。",
                                            )
                                        )
                                        break
                                    m_lt = re.search(
                                        rf"{re.escape(r1)}[^，,；;]{{0,18}}{re.escape(kw)}[^，,；;]{{0,14}}(?:显著)?(?:低于|小于)[^，,；;]{{0,12}}{re.escape(r2)}",
                                        sent,
                                    )
                                    if m_lt and v1[ci] > v2[ci] + 1e-6 and (ln_idx, f"lt:{r1}:{r2}:{ci}") not in seen_keys:
                                        seen_keys.add((ln_idx, f"lt:{r1}:{r2}:{ci}"))
                                        findings.append(
                                            Finding(
                                                path=path_label,
                                                line=ln_idx,
                                                column=1,
                                                severity="high",
                                                category="format",
                                                pattern_id="table-extrema-or-order-conflict",
                                                match=m_lt.group(0)[:56],
                                                count=1,
                                                excerpt=st[:56],
                                                advice=f"表中 {r1}（{v1[ci]:g}）高于 {r2}（{v2[ci]:g}），正文比较方向与表格相反。",
                                            )
                                        )
                                        break
    return findings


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
    source_text: str | None = None,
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
        findings.extend(jargon_findings(path_label, lines, visible, line_limit))
    if delivery_mode in ("body-only", "body-with-suggestions"):
        add_pattern_findings(
            findings,
            path_label,
            lines,
            visible,
            FINAL_BODY_PATTERNS,
            line_limit,
            exempt_limitations_ids=frozenset({"semicolon-defensive-tail", "protective-negative-inference"}),
        )
        findings.extend(
            unexpected_external_note_findings(path_label, visible, delivery_mode, line_limit)
        )
    if delivery_mode == "body-only":
        add_pattern_findings(findings, path_label, lines, visible, BODY_ONLY_PURITY_PATTERNS, line_limit)
    add_pattern_findings(findings, path_label, lines, visible, DELIVERY_PATTERNS, line_limit)
    findings.extend(
        body_integrity_and_arithmetic_findings(
            path_label, lines, visible, line_limit, include_format=include_format
        )
    )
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
        book_masks = protected_masks(lines, protect_book_titles=False)
        book_visible = [visible_line(line, mask) for line, mask in zip(lines, book_masks)]
        add_pattern_findings(findings, path_label, lines, book_visible, BOOK_TITLE_FORMAT_PATTERNS, line_limit)
        quote_masks = protected_masks(lines, protect_quotes=False)
        quote_visible = [visible_line(line, mask) for line, mask in zip(lines, quote_masks)]
        add_pattern_findings(findings, path_label, lines, quote_visible, DIRECT_QUOTE_FORMAT_PATTERNS, line_limit)
        findings.extend(unbalanced_findings(path_label, lines, visible, line_limit))
    if include_structure and delivery_mode != "review-only":
        findings.extend(structure_findings(path_label, lines, visible, line_limit, masks))
        findings.extend(significance_tail_cluster_findings(path_label, lines, visible, line_limit))
    if source_text and delivery_mode != "review-only":
        findings.extend(source_overlap_findings(path_label, lines, line_limit, source_text))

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
        help=(
            "Also report structural and discourse-rhythm candidates (repeated starts, overlap, "
            "sentence/paragraph burstiness, rotating roadsigns, anchor-free stretches, light-verb clusters, "
            "and clustered significance tails)."
        ),
    )
    parser.add_argument(
        "--delivery-mode",
        choices=DELIVERY_MODES,
        default="generic",
        help="Select final-body, body-with-suggestions, or review-output handling.",
    )
    parser.add_argument(
        "--include-docx-notes",
        action="store_true",
        help="Also extract DOCX footnotes and endnotes.",
    )
    parser.add_argument(
        "--include-docx-comments",
        action="store_true",
        help="Also extract DOCX marginal comments under a dedicated section.",
    )
    parser.add_argument(
        "--source",
        help="Optional reference/notes file to check CNKI-style 13-char body verbatim overlap.",
    )
    parser.add_argument("--strict", action="store_true", help="Return 1 when findings meet --fail-on; never rewrites.")
    parser.add_argument(
        "--fail-on",
        choices=("low", "medium", "high"),
        default="high",
        help="Severity threshold used only with --strict (default: high).",
    )
    args = parser.parse_args(argv)

    source_text: str | None = None
    if args.source:
        try:
            _, source_text = read_text(args.source, args.encoding)
        except InputReadError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

    findings: list[Finding] = []
    had_read_error = False
    for file_arg in args.files:
        try:
            path_label, text = read_text(
                file_arg,
                args.encoding,
                include_docx_notes=args.include_docx_notes,
                include_docx_comments=args.include_docx_comments,
            )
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
                source_text=source_text,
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
