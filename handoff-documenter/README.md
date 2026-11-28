# Handoff Documenter（交接文档）

一个功能或项目写完之后，用它生成一份交接文档。目标是：**接手的人只看文档和代码，就能明白它是做什么的、为什么这样设计、改哪里、怎么验证，不需要去问写它的人。**

## 它和普通的"代码说明"有什么不同

- **重点写代码里看不出来的东西**：业务背景、设计原因、不能动的地方、踩过的坑、常见修改步骤。调用链这类代码里能查到的内容只写简短的索引。
- **趁作者还在，先问清楚**：把代码看不出来的问题整理成清单一次问完，而不是给接手的人留一堆"待确认"。
- **检查页面以外的数据来源**：定时任务、数据库触发器、消息、外部回调、手工 SQL，这些是接手后最容易出事的地方。
- **写完做冷读测试**：让一个没有上下文的 agent 只看文档回答接手人的典型问题，答不上来的地方补进文档。

## 目录

- [SKILL.md](./SKILL.md)：工作流程和写作要求
- [references/功能交接模板.md](./references/功能交接模板.md)：单个功能的交接文档模板
- [references/项目交接模板.md](./references/项目交接模板.md)：整个项目的维护说明模板
- [references/数据来源核对清单.md](./references/数据来源核对清单.md)：定时任务、触发器等非页面数据来源的检查方法，附 Oracle / MySQL / PostgreSQL 查询语句
- [prompt.md](./prompt.md)：不用 Skill 时可以直接复制的提示词
- [agents/openai.yaml](./agents/openai.yaml)：Codex 的显示信息

## 安装

把整个 `handoff-documenter` 目录复制到对应位置：

- Claude Code：`~/.claude/skills/handoff-documenter/`（个人），或项目里的 `.claude/skills/handoff-documenter/`（团队共享）
- Codex：`~/.codex/skills/handoff-documenter/`

## 使用

直接说：

> 这个功能写完了，帮我写一份交接文档。

或者显式调用：`$handoff-documenter`（Codex）、`/handoff-documenter`（Claude Code）。

默认只写文档，不修改业务代码。文档默认保存在项目的 `docs/MAINTENANCE.md`（项目级）或 `docs/功能/<功能名>.md`（功能级）。

## License

使用仓库根目录的 PolyForm Noncommercial 1.0.0 许可，商业使用需要另行书面许可，详见 [LICENSE](../LICENSE)。
