# Project Docs（项目文档）

为项目建立一套**按业务模块组织、能持续维护**的文档，让新人和其他模块的开发只看文档就能弄清楚：一个功能做什么、怎么做的、和哪些功能有关、用到哪些表、改的时候要注意什么，不需要去问人。

## 文档长什么样

```
docs/
├── README.md              项目总览：一张地图，告诉你项目在干什么、有哪些模块、先读什么
├── 开发与部署.md
├── 开发规范.md
├── 疑似废弃代码.md
├── 索引/                   脚本自动生成
│   ├── 功能清单.md         按菜单列出每个功能和它的文档状态
│   ├── 待更新.md           哪些文档过时、缺失、多余
│   ├── 数据表索引.md       改一张表会影响哪些功能
│   └── 功能关联.md
└── 数据管理/               一个业务模块一个文件夹，以数据库菜单为准
    ├── README.md          模块概览
    └── 客户管理.md         功能文档，一个菜单功能一份
```

## 特点

- **以菜单为准**：模块和功能来自数据库菜单表，只给真正在用的功能写文档；追不到菜单的代码单独列为疑似废弃。
- **只写最终状态**：不记改动过程，也不记某次任务的业务数据、测试结果和对话过程；但保留"为什么这样设计"和"哪里不能动"。行为没变的代码改动只更新元信息日期。
- **疑点和已确认的坑分开**：老项目没有原作者可问，AI 把可疑的地方列出来，写明原因和该找谁确认。
- **自动发现过时文档**：每份文档记录生成时的 SVN / Git 版本、相关文件和数据库对象。检查脚本找出"代码改了但文档没改"的地方，以及新增菜单没有文档、菜单删了文档还在、新代码没人认领、SQL 里直接写了 DB Link 等问题。代码和文档在同一次提交里一起改的不算过时。
- **AI 写代码时自动维护**：提供一段放进 `CLAUDE.md` / `AGENTS.md` 的规则，让 AI 改代码时先读文档、改完更新文档。

## 目录

- [SKILL.md](./SKILL.md)：四种模式：初始化、生成单个功能文档、增量维护、生成总览
- [scripts/docs_check.py](./scripts/docs_check.py)：检查脚本，只依赖 Python 3.7+ 标准库，支持 SVN 和 Git
- references/：
  - [功能文档模板](./references/功能文档模板.md)、[模块概览模板](./references/模块概览模板.md)、[项目总览模板](./references/项目总览模板.md)、[开发与部署模板](./references/开发与部署模板.md)、[开发规范模板](./references/开发规范模板.md)
  - [项目规则模板](./references/项目规则模板.md)：放进项目 `CLAUDE.md` / `AGENTS.md` 的内容
  - [renren-fast 追踪指南](./references/renren-fast追踪指南.md)：从菜单追到页面、接口、表，以及 MyBatis-Plus 的"隐形写入"
  - [数据来源核对清单](./references/数据来源核对清单.md)：定时任务、触发器等非页面数据来源，附 Oracle / MySQL / PostgreSQL 查询
  - [导出 SQL](./references/导出SQL.md)、[配置示例](./references/docs-config示例.json)
- [prompt.md](./prompt.md)：不用 Skill 时，给单个功能写文档的提示词

## 安装

把整个 `project-docs` 目录复制到：

- Claude Code：`~/.claude/skills/project-docs/`（个人），或项目里的 `.claude/skills/project-docs/`（团队共享）
- Codex：`~/.codex/skills/project-docs/`

## 使用

> 这个项目还没有文档，帮我初始化文档体系。

> 给"数据管理/客户管理"写功能文档。

> 按 docs/索引/待更新.md 维护一下文档。

检查脚本也可以单独运行（需要能执行 `svn` 或 `git` 命令；Windows 上装 TortoiseSVN 时要勾选 command line client tools）：

```bash
python docs/tools/docs_check.py --config docs/docs-config.json
```

## License

使用仓库根目录的 Apache License 2.0，详见 [LICENSE](../LICENSE)。
