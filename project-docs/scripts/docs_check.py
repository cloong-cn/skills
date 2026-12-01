#!/usr/bin/env python3
"""项目文档检查脚本。

读取 docs/ 下每份功能文档开头的元信息，对照版本库（SVN 或 Git）、菜单导出和
数据库对象导出，生成：

- 索引/待更新.md     哪些文档过时、缺失、多余，哪些新代码没有文档覆盖，规范检查结果
- 索引/功能清单.md   按菜单树列出每个功能及其文档状态
- 索引/数据表索引.md 数据库对象 -> 用到它的功能
- 索引/功能关联.md   功能之间的关联，以及只写了单向关联的地方

只读取文档，不修改文档本身。只依赖 Python 3.7+ 标准库。

用法：
    python docs_check.py --config docs/docs-config.json
    python docs_check.py --config docs/docs-config.json --no-vcs   # 不连版本库
"""

import argparse
import csv
import fnmatch
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date, datetime
from urllib.parse import unquote

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

INDEX_DIR = "索引"
SKIP_DIRS = {".svn", ".git", "node_modules", "target", "dist", "build", ".idea", ".vscode"}
STATUSES = ("已核对", "AI初稿", "AI更新待核对")

DEFAULT_MENU_COLUMNS = {
    "id": "MENU_ID",
    "parent": "PARENT_ID",
    "name": "NAME",
    "url": "URL",
    "type": "TYPE",
    "order": "ORDER_NUM",
}
DEFAULT_MENU_TYPES = {"目录": "0", "菜单": "1"}


# ---------------------------------------------------------------- 通用工具


def run(cmd, cwd=None):
    """执行命令，返回 stdout 字节；失败时抛出带错误信息的异常。"""
    proc = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError("{} 执行失败：{}".format(" ".join(cmd), err))
    return proc.stdout


def read_text(path):
    for enc in ("utf-8-sig", "gbk"):
        try:
            with open(path, encoding=enc) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def norm(path):
    return path.replace("\\", "/").strip().strip("/")


def parse_date(text):
    text = (text or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[: len(datetime.now().strftime(fmt))], fmt).date()
        except ValueError:
            continue
    return None


def md_link(from_file, to_file, text):
    rel = os.path.relpath(to_file, os.path.dirname(from_file)).replace("\\", "/")
    return "[{}]({})".format(text, rel.replace(" ", "%20"))


# ---------------------------------------------------------------- 元信息解析


def parse_frontmatter(text):
    """解析文档开头 --- 之间的简单 YAML：标量、[a, b] 行内列表、- 开头的块列表。"""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    meta, key = {}, None
    for line in lines[1:]:
        if line.strip() == "---":
            return meta
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        stripped = line.strip()
        if stripped.startswith("- ") and key is not None:
            if not isinstance(meta.get(key), list):
                meta[key] = []
            meta[key].append(unquote_value(stripped[2:]))
            continue
        if ":" in line and not line.startswith((" ", "\t")):
            key, _, value = line.partition(":")
            key, value = key.strip(), value.strip()
            if value.startswith("[") and value.endswith("]"):
                inner = value[1:-1].strip()
                meta[key] = [unquote_value(v) for v in inner.split(",") if v.strip()] if inner else []
            elif value == "":
                meta[key] = []
            else:
                meta[key] = unquote_value(value)
    return None  # 没有结束的 ---


def unquote_value(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [v.strip() for v in str(value).split(",") if v.strip()]


# ---------------------------------------------------------------- 版本库


class SvnRepo:
    kind = "svn"

    def __init__(self, name, path):
        self.name, self.path = name, path
        info = ET.fromstring(run(["svn", "info", "--xml", path]))
        entry = info.find("entry")
        self.wc_rev = int(entry.get("revision"))
        self.uuid = "svn:" + (entry.findtext("repository/uuid") or path)
        rel = entry.findtext("relative-url") or "^/"
        self.prefix = "/" + norm(unquote(rel[1:]))  # 如 /trunk/renren-fast
        head = ET.fromstring(run(["svn", "info", "--xml", "-r", "HEAD", path]))
        self.head_rev = int(head.find("entry").get("revision"))
        # 这个目录在服务器上最后一次被改动的版本（SVN 版本号是整个仓库共用的）
        self.head_changed = int(head.find("entry/commit").get("revision"))
        self._changes = None  # [(rev, action, relpath)]
        self._since = None

    def label(self, rev):
        return "r{}".format(rev)

    def parse_rev(self, text):
        text = text.strip().lower().lstrip("r")
        return int(text) if text.isdigit() else None

    def status_note(self):
        if self.wc_rev < self.head_changed:
            return "服务器上在 r{} 有新提交，工作副本还是 r{}。请先 svn update，否则文档对照的是旧代码。".format(
                self.head_changed, self.wc_rev)
        return None

    def prefetch(self, revs):
        start = min(revs)
        if self._since is not None and self._since <= start:
            return
        self._since, self._changes = start, []
        if start + 1 > self.head_rev:
            return
        log = ET.fromstring(run(["svn", "log", "--xml", "-v", "-r",
                                 "{}:HEAD".format(start + 1), self.path]))
        for entry in log.findall("logentry"):
            rev = int(entry.get("revision"))
            for p in entry.findall("paths/path"):
                full = p.text or ""
                if full == self.prefix or not full.startswith(self.prefix.rstrip("/") + "/"):
                    continue
                if p.get("kind") == "dir":
                    continue
                rel = full[len(self.prefix.rstrip("/")) + 1:]
                self._changes.append((rev, p.get("action"), rel))

    def changes_after(self, rev):
        self.prefetch([rev])
        return [c for c in self._changes if c[0] > rev]


class GitRepo:
    kind = "git"

    def __init__(self, name, path):
        self.name, self.path = name, path
        self.prefix = run(["git", "-C", path, "rev-parse", "--show-prefix"]).decode().strip().rstrip("/")
        self.head = run(["git", "-C", path, "rev-parse", "HEAD"]).decode().strip()
        self.uuid = "git:" + run(["git", "-C", path, "rev-parse", "--show-toplevel"]).decode().strip()
        self._cache = {}

    def label(self, rev):
        return rev[:8]

    def parse_rev(self, text):
        text = text.strip()
        return text if re.fullmatch(r"[0-9a-fA-F]{6,40}", text) else None

    def status_note(self):
        return None

    def prefetch(self, revs):
        for rev in revs:
            self.changes_after(rev)

    def changes_after(self, rev):
        if rev in self._cache:
            return self._cache[rev]
        out = run(["git", "-C", self.path, "log", "--format=@@%H", "--name-status", "--reverse",
                   "{}..HEAD".format(rev), "--", "."]).decode("utf-8", errors="replace")
        changes, commit = [], None
        for line in out.splitlines():
            if line.startswith("@@"):
                commit = line[2:]
                continue
            if not line.strip():
                continue
            parts = line.split("\t")
            status = parts[0][0]
            files = parts[1:]
            if status == "R" and len(files) == 2:
                pairs = [("D", files[0]), ("A", files[1])]
            else:
                pairs = [(status, files[-1])]
            for action, f in pairs:
                f = norm(f)
                if self.prefix:
                    if not f.startswith(self.prefix + "/"):
                        continue
                    f = f[len(self.prefix) + 1:]
                changes.append((commit, action, f))
        self._cache[rev] = changes
        return changes


def open_repo(name, path):
    if not os.path.isdir(path):
        raise RuntimeError("仓库目录不存在：{}".format(path))
    try:
        return SvnRepo(name, path)
    except (RuntimeError, FileNotFoundError):
        pass
    try:
        return GitRepo(name, path)
    except (RuntimeError, FileNotFoundError):
        pass
    raise RuntimeError("{} 既不是 SVN 工作副本也不是 Git 仓库，或者没有安装 svn/git 命令行：{}".format(name, path))


# ---------------------------------------------------------------- 文档


class Doc:
    def __init__(self, path, rel, meta):
        self.path, self.rel, self.meta = path, rel, meta
        self.module = str(meta.get("模块", "")).strip()
        self.feature = str(meta.get("功能", "")).strip()
        self.key = "{}/{}".format(self.module, self.feature) if self.module else self.feature
        self.menu_id = str(meta.get("菜单ID", "")).strip()
        self.status = str(meta.get("状态", "")).strip()
        self.gen_date = parse_date(str(meta.get("生成日期", "")))
        self.objects = [o.strip().upper() for o in as_list(meta.get("数据库对象"))]
        self.related = [r.strip() for r in as_list(meta.get("关联功能"))]
        self.files_raw = [norm(f) for f in as_list(meta.get("相关文件"))]
        self.versions_raw = str(meta.get("生成版本", "")).strip()
        self.files = defaultdict(list)  # repo -> [pattern]
        self.versions = {}  # repo -> rev
        self.problems = []
        self.stale = defaultdict(list)  # repo -> [(label, action, file)]
        self.db_changed = []
        self.db_missing = []

    def resolve(self, repos, default_repo):
        for entry in self.files_raw:
            repo, path = default_repo, entry
            head, sep, tail = entry.partition(":")
            if sep and head in repos:
                repo, path = head, norm(tail)
            self.files[repo].append(path)
        for part in [p.strip() for p in self.versions_raw.split(",") if p.strip()]:
            name, sep, rev = part.rpartition("@")
            name = name if sep else default_repo
            if name in repos:
                parsed = repos[name].parse_rev(rev)
                if parsed is None:
                    self.problems.append("生成版本 `{}` 格式不对".format(part))
                else:
                    self.versions[name] = parsed


def matches(path, pattern):
    pattern = norm(pattern)
    if any(ch in pattern for ch in "*?["):
        return fnmatch.fnmatchcase(path, pattern)
    return path == pattern or path.startswith(pattern + "/")


def ranks(repo, changes):
    """把变更映射成可比较的先后顺序：SVN 直接用版本号，Git 用提交在日志里的位置。"""
    if repo.kind == "svn":
        return lambda rev: rev
    order = {}
    for rev, _, _ in changes:
        order.setdefault(rev, len(order))
    return lambda rev: order.get(rev, -1)


def repo_of(path, repo_paths):
    """找出文件所在的仓库（取路径最长的那个），返回 (仓库名, 仓库内相对路径)。"""
    path = os.path.abspath(path)
    best = None
    for name, root in repo_paths.items():
        root = os.path.abspath(root)
        if path.startswith(root + os.sep) and (best is None or len(root) > len(repo_paths[best])):
            best = name
    if best is None:
        return None, None
    return best, norm(os.path.relpath(path, os.path.abspath(repo_paths[best])))


def load_docs(docs_dir):
    docs, no_meta = [], []
    for root, dirs, files in os.walk(docs_dir):
        dirs[:] = sorted(d for d in dirs if d != INDEX_DIR and d not in SKIP_DIRS)
        for name in sorted(files):
            if not name.endswith(".md"):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, docs_dir).replace("\\", "/")
            meta = parse_frontmatter(read_text(path))
            if meta and (meta.get("功能") or meta.get("菜单ID")):
                docs.append(Doc(path, rel, meta))
            elif "/" in rel and name.lower() != "readme.md":
                no_meta.append(rel)
    return docs, no_meta


# ---------------------------------------------------------------- 菜单和数据库对象


def load_csv(path):
    text = read_text(path)
    reader = csv.DictReader(text.splitlines())
    rows = []
    for row in reader:
        rows.append({(k or "").strip().upper(): (v or "").strip() for k, v in row.items()})
    return rows


class Menu:
    def __init__(self, rows, columns, types):
        c = {k: v.upper() for k, v in columns.items()}
        self.items = {}
        for r in rows:
            mid = r.get(c["id"], "")
            if not mid:
                continue
            self.items[mid] = {
                "id": mid,
                "parent": r.get(c["parent"], ""),
                "name": r.get(c["name"], ""),
                "url": r.get(c["url"], ""),
                "type": r.get(c["type"], ""),
                "order": r.get(c["order"], ""),
            }
        self.dir_type, self.menu_type = str(types["目录"]), str(types["菜单"])

    def module_path(self, mid):
        names, seen = [], set()
        cur = self.items.get(self.items[mid]["parent"])
        while cur and cur["id"] not in seen:
            seen.add(cur["id"])
            if cur["type"] == self.dir_type:
                names.append(cur["name"])
            cur = self.items.get(cur["parent"])
        return "/".join(reversed(names)) or "未分组"

    def features(self):
        def sort_key(m):
            try:
                order = float(m["order"] or 0)
            except ValueError:
                order = 0
            return (self.module_path(m["id"]), order, m["name"])

        return sorted((m for m in self.items.values() if m["type"] == self.menu_type), key=sort_key)


def frontend_hint(url):
    """renren-fast-vue 约定：菜单 URL sys/user 对应 src/views/modules/sys/user.vue。"""
    url = (url or "").strip().strip("/")
    if not url or url.startswith(("http://", "https://")):
        return url
    return "src/views/modules/{}.vue".format(url)


# ---------------------------------------------------------------- 规范检查


def walk_files(root):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            full = os.path.join(base, name)
            yield norm(os.path.relpath(full, root)), full


def run_rules(rules, repos, repo_paths, default_repo):
    results = []
    for rule in rules:
        regex = re.compile(rule["正则"])
        repo_names = [rule.get("仓库", default_repo)] if rule.get("仓库") else list(repo_paths)
        excludes = as_list(rule.get("排除", []))
        hits = []
        for name in repo_names:
            root = repo_paths.get(name)
            if not root:
                continue
            for rel, full in walk_files(root):
                if not any(fnmatch.fnmatchcase(rel, g) for g in as_list(rule.get("文件", "**"))):
                    continue
                if any(fnmatch.fnmatchcase(rel, g) for g in excludes):
                    continue
                try:
                    lines = read_text(full).splitlines()
                except OSError:
                    continue
                for no, line in enumerate(lines, 1):
                    if regex.search(line):
                        prefix = "{}:".format(name) if len(repo_paths) > 1 else ""
                        hits.append("`{}{}:{}` {}".format(prefix, rel, no, line.strip()[:120]))
        results.append((rule, hits))
    return results


# ---------------------------------------------------------------- 主流程


def main():
    ap = argparse.ArgumentParser(description="检查项目文档是否过时，并生成索引。")
    ap.add_argument("--config", default="docs/docs-config.json", help="配置文件路径")
    ap.add_argument("--no-vcs", action="store_true", help="不连接版本库，跳过代码变更检查")
    args = ap.parse_args()

    config_path = os.path.abspath(args.config)
    cfg = json.loads(read_text(config_path))
    base = os.path.dirname(config_path)
    docs_dir = os.path.normpath(os.path.join(base, cfg.get("文档目录", ".")))
    index_dir = os.path.join(docs_dir, INDEX_DIR)
    repo_paths = {k: os.path.normpath(os.path.join(base, v)) for k, v in cfg.get("仓库", {"代码": ".."}).items()}
    default_repo = cfg.get("默认仓库") or next(iter(repo_paths))
    today = date.today().isoformat()
    notes = []

    repos = {}
    if not args.no_vcs:
        for name, path in repo_paths.items():
            try:
                repos[name] = open_repo(name, path)
                note = repos[name].status_note()
                if note:
                    notes.append("{}：{}".format(name, note))
            except RuntimeError as e:
                notes.append("{}：无法读取版本库，跳过代码变更检查。{}".format(name, e))
    else:
        notes.append("使用了 --no-vcs，没有检查代码变更。")

    docs, no_meta = load_docs(docs_dir)
    for d in docs:
        d.resolve({n: repos.get(n) or _Dummy() for n in repo_paths}, default_repo)
        for name, patterns in d.files.items():
            if name not in repo_paths:
                d.problems.append("相关文件里的仓库 `{}` 没有在配置中定义".format(name))
                continue
            for p in patterns:
                if not any(ch in p for ch in "*?[") and not os.path.exists(os.path.join(repo_paths[name], p)):
                    d.problems.append("相关文件不存在（已删除或改名？）：`{}`".format(p))
        if d.status and d.status not in STATUSES:
            d.problems.append("状态 `{}` 不是 {} 之一".format(d.status, " / ".join(STATUSES)))
        if not d.files_raw:
            d.problems.append("没有填写相关文件，无法判断是否过时")

    # 代码变更
    for name, repo in repos.items():
        revs = [d.versions[name] for d in docs if name in d.versions]
        if revs:
            repo.prefetch(revs)
    for d in docs:
        for name, patterns in d.files.items():
            if name not in repos:
                continue
            if name not in d.versions:
                d.problems.append("生成版本里缺少仓库 `{}` 的版本号".format(name))
                continue
            changes = repos[name].changes_after(d.versions[name])
            rank = ranks(repos[name], changes)
            # 文档本身在代码改动之后（或同一次提交里）也改过，就认为已经更新
            touched = None
            doc_repo, doc_rel = repo_of(d.path, repo_paths)
            if doc_repo in repos and repos[doc_repo].uuid == repos[name].uuid:
                doc_changes = changes if doc_repo == name else repos[doc_repo].changes_after(
                    d.versions.get(doc_repo, d.versions[name]))
                hits = [rank(rev) for rev, action, f in doc_changes if f == doc_rel and action != "D"]
                touched = max(hits) if hits else None
            seen = {}
            for rev, action, f in changes:
                if any(matches(f, p) for p in patterns):
                    if touched is not None and rank(rev) <= touched:
                        seen.pop(f, None)
                        continue
                    seen[f] = (rev, action)
            for f, (rev, action) in sorted(seen.items()):
                label = repos[name].label(rev)
                d.stale[name].append((label, action, f))

    # 数据库对象
    db_objects = {}
    db_csv = cfg.get("数据库对象")
    if db_csv:
        db_csv = os.path.join(base, db_csv)
        if os.path.exists(db_csv):
            for r in load_csv(db_csv):
                name = r.get("OBJECT_NAME", "").upper()
                if name:
                    ddl = parse_date(r.get("LAST_DDL_TIME", ""))
                    old = db_objects.get(name)
                    if old is None or (ddl and (old["ddl"] is None or ddl > old["ddl"])):
                        db_objects[name] = {"type": r.get("OBJECT_TYPE", ""), "ddl": ddl}
            for d in docs:
                for o in d.objects:
                    info = db_objects.get(o)
                    if info is None:
                        d.db_missing.append(o)
                    elif d.gen_date and info["ddl"] and info["ddl"] > d.gen_date:
                        d.db_changed.append((o, info["type"], info["ddl"].isoformat()))
        else:
            notes.append("找不到数据库对象导出 `{}`，跳过数据库对象检查。".format(cfg.get("数据库对象")))

    # 菜单
    menu = None
    menu_csv = cfg.get("菜单表")
    if menu_csv:
        menu_csv_path = os.path.join(base, menu_csv)
        if os.path.exists(menu_csv_path):
            menu = Menu(load_csv(menu_csv_path), {**DEFAULT_MENU_COLUMNS, **cfg.get("菜单字段", {})},
                        {**DEFAULT_MENU_TYPES, **cfg.get("菜单类型", {})})
        else:
            notes.append("找不到菜单导出 `{}`，跳过菜单检查。".format(menu_csv))

    docs_by_menu = defaultdict(list)
    for d in docs:
        if d.menu_id:
            docs_by_menu[d.menu_id].append(d)
    missing_docs, orphan_docs, renamed = [], [], []
    if menu:
        for m in menu.features():
            module = menu.module_path(m["id"])
            found = docs_by_menu.get(m["id"])
            if not found:
                missing_docs.append((module, m))
                continue
            for d in found:
                if d.feature != m["name"] or d.module != module:
                    renamed.append((d, module, m["name"]))
        orphan_docs = [d for d in docs if d.menu_id and d.menu_id not in menu.items]
        for mid, ds in docs_by_menu.items():
            if len(ds) > 1:
                for d in ds:
                    d.problems.append("菜单ID {} 被多份文档使用：{}".format(mid, "、".join(x.rel for x in ds)))

    # 没有文档覆盖的新文件
    exts = tuple(cfg.get("新文件扩展名", [".java", ".xml", ".vue", ".js", ".sql"]))
    ignores = [norm(i) for i in cfg.get("忽略", [])]
    uncovered = {}
    for name, repo in repos.items():
        revs = [d.versions[name] for d in docs if name in d.versions]
        if not revs:
            continue
        patterns = [p for d in docs for p in d.files.get(name, [])]
        ign = []
        for i in ignores:
            head, sep, tail = i.partition(":")
            if sep and head in repo_paths:
                if head == name:
                    ign.append(norm(tail))
            elif name == default_repo:
                ign.append(i)
        added = set()
        for rev in set(revs):
            for _, action, f in repo.changes_after(rev):
                if action == "A" and f.endswith(exts):
                    added.add(f)
        files = sorted(f for f in added
                       if os.path.exists(os.path.join(repo_paths[name], f))
                       and not any(matches(f, p) for p in patterns)
                       and not any(matches(f, i) for i in ign))
        if files:
            uncovered[name] = files

    # 关联功能
    by_key = {d.key: d for d in docs}
    one_way, broken = [], []
    for d in docs:
        for r in d.related:
            other = by_key.get(r)
            if other is None:
                broken.append((d, r))
            elif d.key not in other.related:
                one_way.append((d, other))

    rule_results = run_rules(cfg.get("规范检查", []), repos, repo_paths, default_repo)

    # ------------------------------------------------------------ 输出
    multi = len(repo_paths) > 1

    def fmt_file(repo, f):
        return "`{}{}`".format(repo + ":" if multi else "", f)

    def doc_link(target_file, d):
        return md_link(target_file, d.path, d.rel)

    stale_docs = [d for d in docs if d.stale or d.db_changed]
    problem_docs = [d for d in docs if d.problems or d.db_missing]

    # 待更新.md
    out = os.path.join(index_dir, "待更新.md")
    L = ["# 待更新", "",
         "> 由 `docs_check.py` 于 {} 生成，不要手动修改。处理完后重新运行脚本确认。".format(today), ""]
    for name, repo in repos.items():
        L.append("- {}：{}，当前 {}".format(name, "SVN" if repo.kind == "svn" else "Git",
                                          repo.label(repo.wc_rev if repo.kind == "svn" else repo.head)))
    L += ["", "| 类别 | 数量 |", "|---|---:|",
          "| 过时：代码或数据库对象改了，文档没改 | {} |".format(len(stale_docs)),
          "| 缺文档：菜单里有，没有文档 | {} |".format(len(missing_docs)),
          "| 多余：菜单已删除，文档还在 | {} |".format(len(orphan_docs)),
          "| 菜单改名或移动了模块 | {} |".format(len(renamed)),
          "| 新代码没有文档覆盖 | {} |".format(sum(len(v) for v in uncovered.values())),
          "| 文档元信息有问题 | {} |".format(len(problem_docs) + len(no_meta)),
          "| 规范检查命中 | {} |".format(sum(len(h) for _, h in rule_results)), ""]
    if notes:
        L += ["## 提示", ""] + ["- " + n for n in notes] + [""]

    L += ["## 过时", ""]
    if not stale_docs:
        L += ["没有。", ""]
    for d in stale_docs:
        L += ["### {}".format(doc_link(out, d)), "",
              "生成版本 `{}`，生成日期 {}，状态 {}。".format(d.versions_raw or "无", d.gen_date or "无", d.status or "无"), ""]
        for name, items in d.stale.items():
            for label, action, f in items:
                L.append("- {} {} {}".format(label, {"A": "新增", "D": "删除", "M": "修改", "R": "替换"}.get(action, action), fmt_file(name, f)))
        for o, t, ddl in d.db_changed:
            L.append("- 数据库对象 `{}`（{}）结构在 {} 有变更".format(o, t, ddl))
        L.append("")

    L += ["## 缺文档", ""]
    if not missing_docs:
        L += ["没有。" if menu else "没有配置菜单导出，未检查。", ""]
    else:
        L += ["| 模块 | 功能 | 菜单ID | 菜单 URL | 建议文档位置 |", "|---|---|---|---|---|"]
        for module, m in missing_docs:
            L.append("| {} | {} | {} | `{}` | `docs/{}/{}.md` |".format(module, m["name"], m["id"], m["url"], module, m["name"]))
        L.append("")

    L += ["## 多余", ""]
    L += (["- {}：菜单ID {} 已不在菜单表中".format(doc_link(out, d), d.menu_id) for d in orphan_docs] or ["没有。"]) + [""]

    L += ["## 菜单改名或移动了模块", ""]
    L += (["- {}：文档写的是 `{}`，菜单现在是 `{}/{}`".format(doc_link(out, d), d.key, mod, nm)
           for d, mod, nm in renamed] or ["没有。"]) + [""]

    L += ["## 新代码没有文档覆盖", "",
          "这些文件是在已有文档之后新增的，不在任何文档的「相关文件」里。可能属于某个已有功能（把路径补进对应文档），"
          "也可能是新功能，或者是公共代码（加进配置的「忽略」）。", ""]
    if not uncovered:
        L += ["没有。", ""]
    for name, files in uncovered.items():
        L += ["- " + fmt_file(name, f) for f in files]
    L.append("")

    L += ["## 文档元信息有问题", ""]
    if not problem_docs and not no_meta:
        L += ["没有。", ""]
    for d in problem_docs:
        L.append("- {}".format(doc_link(out, d)))
        L += ["  - " + p for p in d.problems]
        L += ["  - 数据库对象在导出里找不到（已删除、改名或写错）：`{}`".format(o) for o in d.db_missing]
    for rel in no_meta:
        L.append("- {}：没有元信息，脚本无法跟踪".format(md_link(out, os.path.join(docs_dir, rel), rel)))
    L.append("")

    L += ["## 规范检查", ""]
    if not rule_results:
        L += ["没有配置规范检查。", ""]
    for rule, hits in rule_results:
        L += ["### {}（{} 处）".format(rule.get("名称", rule["正则"]), len(hits)), ""]
        if rule.get("说明"):
            L += [rule["说明"], ""]
        L += ["- " + h for h in hits] or ["没有。"]
        L.append("")
    write_text(out, "\n".join(L))

    # 功能清单.md
    out = os.path.join(index_dir, "功能清单.md")
    L = ["# 功能清单", "", "> 由 `docs_check.py` 于 {} 生成，不要手动修改。".format(today), ""]

    def state(d):
        s = d.status or "未标状态"
        return s + (" ⚠️过时" if (d.stale or d.db_changed) else "")

    if menu:
        current = None
        for m in menu.features():
            module = menu.module_path(m["id"])
            if module != current:
                current = module
                L += ["", "## " + module, "", "| 功能 | 菜单ID | 前端页面 | 文档 | 状态 |", "|---|---|---|---|---|"]
            ds = docs_by_menu.get(m["id"], [])
            if ds:
                for d in ds:
                    L.append("| {} | {} | `{}` | {} | {} |".format(m["name"], m["id"], frontend_hint(m["url"]),
                                                               doc_link(out, d), state(d)))
            else:
                L.append("| {} | {} | `{}` | — | 缺文档 |".format(m["name"], m["id"], frontend_hint(m["url"])))
    else:
        L.append("没有配置菜单导出，下面只列出已有文档。")
    no_menu = [d for d in docs if not d.menu_id or (menu and d.menu_id not in menu.items)]
    if no_menu or not menu:
        L += ["", "## 不对应菜单的文档", "", "| 文档 | 模块 | 功能 | 状态 |", "|---|---|---|---|"]
        for d in (no_menu if menu else docs):
            L.append("| {} | {} | {} | {} |".format(doc_link(out, d), d.module, d.feature, state(d)))
    write_text(out, "\n".join(L) + "\n")

    # 数据表索引.md
    out = os.path.join(index_dir, "数据表索引.md")
    users = defaultdict(list)
    for d in docs:
        for o in d.objects:
            users[o].append(d)
    L = ["# 数据表索引", "", "> 由 `docs_check.py` 于 {} 生成，不要手动修改。".format(today), "",
         "改一张表、视图或存储过程之前，先看这里有哪些功能会受影响。", "",
         "| 数据库对象 | 类型 | 用到它的功能 |", "|---|---|---|"]
    for o in sorted(users):
        t = db_objects.get(o, {}).get("type", "")
        L.append("| `{}` | {} | {} |".format(o, t, "<br>".join(doc_link(out, d) for d in users[o])))
    write_text(out, "\n".join(L) + "\n")

    # 功能关联.md
    out = os.path.join(index_dir, "功能关联.md")
    L = ["# 功能关联", "", "> 由 `docs_check.py` 于 {} 生成，不要手动修改。".format(today), "",
         "| 功能 | 关联功能 |", "|---|---|"]
    for d in sorted(docs, key=lambda x: x.key):
        rel = [doc_link(out, by_key[r]) if r in by_key else "`{}`（找不到）".format(r) for r in d.related]
        L.append("| {} | {} |".format(doc_link(out, d), "<br>".join(rel) or "—"))
    L += ["", "## 需要处理", ""]
    L += ["- {} 写了关联 {}，但对方没有写回来".format(doc_link(out, a), doc_link(out, b)) for a, b in one_way]
    L += ["- {} 写的关联功能 `{}` 找不到对应文档（格式是 `模块/功能`）".format(doc_link(out, a), r) for a, r in broken]
    if not one_way and not broken:
        L.append("没有。")
    write_text(out, "\n".join(L) + "\n")

    # 控制台摘要
    print("文档 {} 份：过时 {}，缺文档 {}，多余 {}，改名 {}，未覆盖新文件 {}，元信息问题 {}，规范检查命中 {}".format(
        len(docs), len(stale_docs), len(missing_docs), len(orphan_docs), len(renamed),
        sum(len(v) for v in uncovered.values()), len(problem_docs) + len(no_meta),
        sum(len(h) for _, h in rule_results)))
    for n in notes:
        print("提示：" + n)
    print("结果已写入 {}".format(os.path.join(index_dir, "待更新.md")))


class _Dummy:
    """--no-vcs 时用来解析版本号的占位对象。"""

    def parse_rev(self, text):
        return text.strip()


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print("错误：{}".format(e), file=sys.stderr)
        sys.exit(1)
