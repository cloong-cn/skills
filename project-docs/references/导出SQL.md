# 导出菜单和数据库对象

检查脚本不直接连数据库，而是读取导出的 CSV，所以不需要在电脑上装 Oracle 驱动。在 PL/SQL Developer、DBeaver、Navicat 等工具里执行下面的 SQL，把结果导出成 CSV（**带表头，UTF-8 编码**；GBK 也能识别），放进 `docs/索引/`。

## 菜单：`docs/索引/菜单.csv`

```sql
SELECT MENU_ID, PARENT_ID, NAME, URL, PERMS, TYPE, ORDER_NUM
FROM SYS_MENU
ORDER BY PARENT_ID, ORDER_NUM;
```

- 菜单ID 在不同环境的库里可能不一样，**固定从同一个环境导出**（建议用线上库，那里的菜单才是真正在用的）。
- 菜单表名或字段名不一样时，在 `docs-config.json` 的"菜单字段"里改对应关系。

## 数据库对象：`docs/索引/数据库对象.csv`

```sql
SELECT OBJECT_NAME, OBJECT_TYPE,
       TO_CHAR(LAST_DDL_TIME, 'YYYY-MM-DD HH24:MI:SS') AS LAST_DDL_TIME
FROM USER_OBJECTS
WHERE OBJECT_TYPE IN ('TABLE', 'VIEW', 'MATERIALIZED VIEW', 'PROCEDURE', 'FUNCTION',
                      'PACKAGE', 'PACKAGE BODY', 'TRIGGER', 'SYNONYM', 'SEQUENCE')
ORDER BY OBJECT_TYPE, OBJECT_NAME;
```

- 涉及多个 Schema 时，把 `USER_OBJECTS` 换成 `ALL_OBJECTS`，加上 `AND OWNER IN ('A', 'B')`。
- `LAST_DDL_TIME` 必须用 `TO_CHAR` 转成上面的格式，否则不同工具导出的日期格式不一样，脚本识别不了。
- 授权（GRANT）、重新编译也会更新 `LAST_DDL_TIME`，所以偶尔会误报"结构有变更"，打开看一下没变就忽略。

## 写文档时可能还要查的

这些不用导出给脚本，AI 写功能文档时如果连不上数据库，请人帮忙执行，把结果贴给 AI。

```sql
-- 某张表上的触发器
SELECT TRIGGER_NAME, TRIGGERING_EVENT, STATUS FROM USER_TRIGGERS WHERE TABLE_NAME = 'CUSTOMER';

-- 引用了某张表的存储过程、函数、视图、触发器
SELECT NAME, TYPE FROM USER_DEPENDENCIES WHERE REFERENCED_NAME = 'CUSTOMER';

-- Oracle 定时任务
SELECT JOB_NAME, ENABLED, REPEAT_INTERVAL, JOB_ACTION FROM USER_SCHEDULER_JOBS;
SELECT JOB, WHAT, INTERVAL, BROKEN FROM USER_JOBS;

-- renren-fast 定时任务
SELECT JOB_ID, BEAN_NAME, PARAMS, CRON_EXPRESSION, STATUS, REMARK FROM SCHEDULE_JOB;

-- 同义词和 DB Link
SELECT SYNONYM_NAME, TABLE_OWNER, TABLE_NAME, DB_LINK FROM USER_SYNONYMS;
SELECT DB_LINK, USERNAME, HOST FROM USER_DB_LINKS;
```
