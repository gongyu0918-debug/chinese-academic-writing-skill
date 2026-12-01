# v0.2.2 发布记录

用户授权向 GitHub、SkillHub.cn、ClawHub 与 WorkBuddy 四平台发布 `v0.2.2`（WorkBuddy 沿用仓库 `assets/skillhub-icon.png` 缩放生成的 `512×512` PNG 图标资产；不安装全局技能）。

- GitHub / SkillHub 使用 MIT 协议的 13 文件确定性打包产物（ZIP SHA-256：`85089b14cfb0afaf52a3b51fcc8b9a08c8baddc72b0a58c74ff1d34b9d277d1f`）；ClawHub 按渠道规则使用 MIT-0 元数据及不含 `LICENSE.md` 的 12 文件目录包；WorkBuddy 使用根层级 `LICENSE`、双语元数据 `SKILL.md` 及不含 Hooks 的 13 文件确定性压缩包（ZIP SHA-256：`488063a1387f6bec869bc1e4d5698cd8cc52064593075fd6646308b1590ebad1`），并上传 `512×512` PNG 图标（SHA-256：`23040c569a1a69866106548983c347dcbd9e0103088f3cf7b355bcaa43c60e18`）。
- 发布标签固定在产品提交 `1295a67efbbd9685a1d952ec4b3b97581df53c82`，后续回执提交不移动该标签。
- 对外发布说明严格聚焦使用体验优化，不包含内部模型、评测、脚本实现或工程细节。

截至回执记录时间，四渠道各提交一次，实际状态如下：

| 渠道 | `0.2.2` 当前状态 | 核验记录 |
| --- | --- | --- |
| [GitHub](https://github.com/gongyu0918-debug/chinese-academic-writing-skill/releases/tag/v0.2.2) | **已公开** | Release `464144791`；下载附件 SHA-256 与本地包完全一致 |
| [SkillHub.cn](https://skillhub.cn/skills/chinese-academic-writing-assistant) | **已受理，审核/传播中（`pending`）** | `skillId: 98987`、`versionId: 567642`；公开搜索当前显示 `0.2.1`，待平台审核完成后自动切换 |
| [ClawHub](https://clawhub.ai/gongyu0918-debug/chinese-academic-writing-assistant) | **已受理，审核/传播中（`pending-publication`）** | `versionId: k970nv144r7hjpedrh8hfdwb7d8k997s`；12 文件指纹 `39312dd6...`，公开 `latestVersion` 当前显示 `0.2.1` |
| [WorkBuddy](https://open.workbuddy.cn) | **已受理，审核中（`审核中`）** | 资产 `os_ea8a5d7fb9ec21fe`、`versionId: 248183`；`v0.2.2` 包与 `512×512` PNG 图标已上传提交并确认卡片进入审核队列 |

完整脱敏回执字段见 [RELEASE-RECEIPT.json](RELEASE-RECEIPT.json)。
