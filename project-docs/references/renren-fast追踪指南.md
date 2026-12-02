# renren-fast 项目追踪指南

适用于 renren-fast（后端：Spring Boot + MyBatis-Plus + Shiro）和 renren-fast-vue（前端：Vue2）及其改造版本。项目如果删减或改造过，以实际代码为准：下面提到的类或表不存在时，说明这个项目没有这个功能，不要假设它存在。

## 1. 从菜单追到代码

```
SYS_MENU（菜单）
  ├─ TYPE=0 目录  → 模块
  ├─ TYPE=1 菜单  → 功能，URL 对应前端页面
  └─ TYPE=2 按钮  → PERMS 是权限标识，对应后端 @RequiresPermissions
```

### 菜单 → 前端页面

renren-fast-vue 按菜单的 `URL` 动态加载页面：`URL = customer/customer` 对应 `src/views/modules/customer/customer.vue`。新增和修改的弹窗通常是同目录下的 `customer-add-or-update.vue`。

`URL` 以 `http` 开头的是 iframe 嵌入的外部页面，不在前端代码里。

### 前端页面 → 接口

在页面里搜索：

- `adornUrl('/customer/customer/list')`：调用的接口地址；
- `isAuth('customer:customer:save')`：按钮的权限标识，对应菜单表里按钮的 `PERMS`。

### 接口 → 后端

- Controller：搜索 `@RequestMapping("customer/customer")`，再找方法上的 `@RequestMapping("/list")`、`@GetMapping`、`@PostMapping`。
- 权限：方法上的 `@RequiresPermissions("customer:customer:list")`。用权限标识把"按钮 → 接口 → 方法"串起来，填进功能文档的"代码入口"表。
- 前端 `isAuth()` 只是隐藏按钮，**后端 `@RequiresPermissions` 才真正拦截**。两边不一致（前端有、后端没有）时，记进"疑点"。

### 后端 → 数据库

- 实体类：`@TableName("CUSTOMER")` 就是表名，`@TableId` 是主键；Oracle 下通常配合 `@KeySequence` 用序列生成主键。
- DAO：`CustomerDao extends BaseMapper<CustomerEntity>`，对应的 XML 在 `src/main/resources/mapper/<模块>/CustomerDao.xml`。DAO 接口里也可能直接用 `@Select`、`@Update` 注解写 SQL。

## 2. MyBatis-Plus 的"隐形写入"

**最容易漏的地方。** MyBatis-Plus 自带的增删改不需要写 SQL，在 XML 里找不到。找"谁会改这张表"时，必须在**整个项目**里搜索这些调用：

| 写法 | 含义 |
|---|---|
| `customerService.save` / `saveBatch` / `saveOrUpdate` | 新增 |
| `customerService.updateById` / `update(entity, wrapper)` / `updateBatchById` | 修改 |
| `customerService.removeById` / `removeByIds` / `remove(wrapper)` | 删除 |
| `customerDao.insert` / `updateById` / `deleteById`，以及 Service 里的 `baseMapper.xxx` | 同上，直接调 DAO |
| `new UpdateWrapper<CustomerEntity>().set(...)` / `LambdaUpdateWrapper` | 只改部分字段 |

注意：

- 其他模块的 Service 注入了 `CustomerService` 或 `CustomerDao` 时，也可能在改这张表。按类名搜索全项目。
- `@TableLogic`：删除其实是把标记字段改掉（逻辑删除），数据还在表里。查询会自动加上过滤条件，但手写的 XML SQL 不会。
- `@TableField(fill = ...)` 配合 `MetaObjectHandler`：创建时间、修改人等字段是自动填充的，不在业务代码里赋值。
- 查询条件写在 Java 的 `QueryWrapper` / `LambdaQueryWrapper` 里，不在 XML 里。

## 3. renren-fast 自带的其他数据来源

| 来源 | 在哪里 | 怎么查 |
|---|---|---|
| 定时任务 | `SCHEDULE_JOB` 表，`BEAN_NAME` 对应实现了 `ITask` 的 Spring Bean（通常在 `modules/job/task/`），`STATUS` 0 是正常、1 是暂停 | 查表：`SELECT JOB_ID, BEAN_NAME, PARAMS, CRON_EXPRESSION, STATUS, REMARK FROM SCHEDULE_JOB`；执行记录在 `SCHEDULE_JOB_LOG` |
| Spring 定时任务 | `@Scheduled` 注解 | 搜索代码 |
| 系统参数 | `SYS_CONFIG` 表，代码里用 `SysConfigService.getValue(key)` 读取 | 业务开关、阈值常放在这里，不在配置文件里 |
| 多数据源 | `@DataSource("xxx")` 注解（如果项目保留了 datasource 模块） | 搜索注解，看这个方法查的是哪个库 |
| 数据权限 | 原版 renren-fast 没有。改造版常见的是自定义注解、拦截器，或者在 SQL 里拼接部门条件 | 搜索 `dept`、`DataFilter`、`Interceptor` |
| 登录用户 | `ShiroUtils.getUserId()` 等工具方法 | 搜索调用，看业务里怎么取当前用户和部门 |

数据库端的触发器、Oracle Job、存储过程、DB Link，按 `数据来源核对清单.md` 检查。

## 4. 判断代码是否废弃

renren 系项目常用代码生成器一次生成整个模块的增删改查，所以很容易有"生成了但从没用过"的代码。下面这些情况列进 `疑似废弃代码.md`，并写明依据：

- Controller 的 `@RequiresPermissions` 标识，在菜单表的 `PERMS` 里一个都找不到；
- 接口地址在前端代码里搜不到 `adornUrl`，也没有其他系统调用的证据；
- 前端 `src/views/modules/` 下的页面，没有任何菜单的 `URL` 指向它，也没有被其他页面引用；
- Mapper XML 里的 SQL，对应的 DAO 方法没有被调用；
- `SCHEDULE_JOB` 里 `STATUS = 1`（暂停）很久的任务对应的 Bean。

能拿到线上访问日志的话，看接口最近有没有被调用，是最可靠的证据。

## 5. 常见的坑和疑点信号

| 信号 | 可能的含义 |
|---|---|
| 写死的 ID、部门编码、日期，例如 `if (deptId == 1023)` | 某个单位的特殊处理，或者调试残留 |
| 两处代码用不同方式写同一个字段（一处走 Service，一处写 XML） | 重复实现，规则可能不一致 |
| 前端有校验，后端没有 | 绕过页面直接调接口就能写进非法数据 |
| SQL 里出现 `@库链接` | 这里在用 DB Link。记下来；是否允许以项目已确认的规范为准，不要默认改成同义词 |
| 捕获异常后什么都不做 | 出错了没人知道 |
| 注释和代码行为不一致 | 改过逻辑没改注释，以代码为准 |
| SVN 提交记录显示这段代码是修 bug 时加的 | 大概率是故意这样写的，改之前要弄清原因 |

查看某个文件的提交历史：`svn log -v <文件>`；查看某一行是哪次提交写的：`svn blame <文件>`。
