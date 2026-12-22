# GitLabClient 类设计（Code Review 首版）

> 状态：首版类代码已生成，尚未接入业务流程。
>
> 目标位置：`backend/utils/gitlab.py`，作为后端公共工具类。
>
> 当前范围：只支持 AI Code Review，不考虑单元测试生成。
>
> 实现方式：REST API 使用 `python-gitlab`，代码检出保留 Git 命令。

## 1. 首版只做什么

`GitLabClient` 首版只封装三类核心能力：

1. 将 MR 对应代码拉取到 Worker 本地，并检出指定 Commit；
2. 将 AI Review 的总体评论写回 MR；
3. 将 Review 成功或失败状态写回 Commit。

为了完成这三件事，还需要两个简单的 MR 查询方法：

- 根据 MR IID 查询 MR 详情；
- Job Hook 没直接提供 MR IID 时，根据源分支等条件查询候选 MR。

首版不实现：

- 单元测试生成；
- 创建、关闭或合并 MR；
- 创建、删除或推送分支的 REST 方法；
- Pipeline、Job 查询；
- Discussion 管理；
- Commit Status 查询；
- 复杂的 GitLab 资源 Model 映射；
- 通用 GitLab API 全家桶。

## 2. 类属性

首版只保留少量必要属性：

| 属性 | 类型 | 说明 |
| --- | --- | --- |
| `base_url` | `str` | GitLab API 地址，例如 `https://gitlab.example.com/api/v4` |
| `timeout_seconds` | `float` | GitLab REST API 请求超时时间 |
| `git_timeout_seconds` | `float` | Git Clone/Fetch/Checkout 的超时时间 |
| `_token` | `str` | Bot Token，私有保存，供 REST 和 Git 认证使用，禁止写入日志或拼进 clone URL |
| `_client` | `gitlab.Gitlab` | `python-gitlab` 客户端，负责 REST 请求、资源对象和自动分页 |

构造方法建议：

```python
GitLabClient(
    base_url: str,
    token: str,
    *,
    timeout_seconds: float = 30,
    git_timeout_seconds: float = 300,
)
```

不需要把以下信息保存为实例属性：

- `project_id`：由方法参数传入；
- `mr_iid`、`commit_sha`：属于单次 Review 任务；
- AutomationRun、Django Request、Webhook Payload：属于业务层；
- Prompt、模型配置、Agent：属于 Agent 执行层。

## 3. 公共方法

首版类结构可以概括为：

```python
class GitLabClient:
    # 代码拉取
    def checkout_repository(
        self,
        project_id: int,
        target_dir: str,
        commit_sha: str,
    ) -> None: ...

    # MR 查询
    def get_merge_request(
        self,
        project_id: int,
        mr_iid: int,
    ) -> dict: ...

    def list_merge_requests(
        self,
        project_id: int,
        *,
        state: str = "opened",
        source_branch: str | None = None,
        target_branch: str | None = None,
    ) -> list[dict]: ...

    # MR 评论
    def create_merge_request_note(
        self,
        project_id: int,
        mr_iid: int,
        body: str,
    ) -> dict: ...

    def update_merge_request_note(
        self,
        project_id: int,
        mr_iid: int,
        note_id: int,
        body: str,
    ) -> dict: ...

    # Review 状态
    def set_commit_status(
        self,
        project_id: int,
        sha: str,
        *,
        state: str,
        context: str = "ai/review",
        description: str | None = None,
        target_url: str | None = None,
        ref: str | None = None,
    ) -> dict: ...

    # 资源释放
    def close(self) -> None: ...
```

### 3.1 `checkout_repository`

```python
checkout_repository(
    project_id: int,
    target_dir: str,
    commit_sha: str,
) -> None
```

作用：

1. 根据 `project_id` 获取仓库 HTTP Clone 地址；
2. 在 `target_dir` 执行 Git Clone；目录已存在时执行 Fetch；
3. 检出 `commit_sha`，保证 Review 的是触发任务时的代码，而不是分支最新代码；
4. 返回前确认本地 `HEAD` 等于 `commit_sha`。

内部使用：

```text
GET /projects/:id
git clone / git fetch
git checkout <commit_sha>
```

注意：

- 这是 Git 操作，不是 GitLab REST API；
- Token 不写入 clone URL、命令日志或异常；
- Agent 不执行这个方法，由 Celery Worker 的外层代码调用；
- 首版只读代码，不提供 `push()`、`commit()`、`merge()` 方法。

### 3.2 `get_merge_request`

```python
get_merge_request(project_id: int, mr_iid: int) -> dict
```

调用：

```text
GET /projects/:id/merge_requests/:mr_iid
```

首版需要读取：

- `iid`；
- `state`；
- `sha`；
- `source_branch`；
- `target_branch`；
- `web_url`。

用途：

- Review 前确认 MR 仍然打开；
- 确认 MR 当前 SHA 与本次任务 SHA 一致；
- 获取源分支、目标分支和 MR 页面地址。

### 3.3 `list_merge_requests`

```python
list_merge_requests(
    project_id: int,
    *,
    state: str = "opened",
    source_branch: str | None = None,
    target_branch: str | None = None,
) -> list[dict]
```

调用：

```text
GET /projects/:id/merge_requests
```

用途：当前使用 GitLab 原生 Job Hook，Payload 不一定直接提供 MR IID，因此 Worker 需要根据项目、源分支和 opened 状态查询候选 MR。

这个方法只返回候选，不在 Client 内实现“唯一 MR 解析”和 SHA 匹配。列表请求需要处理分页，避免只读取第一页。

如果后续触发方式能够直接提供可信的 `project_id + mr_iid`，这个方法可以从首版调用链中省掉，但保留在类中仍有实际用途。

### 3.4 `create_merge_request_note`

```python
create_merge_request_note(
    project_id: int,
    mr_iid: int,
    body: str,
) -> dict
```

调用：

```text
POST /projects/:id/merge_requests/:mr_iid/notes
```

用途：第一次将 AI Review 总体结果写回 MR。

返回的 `id` 需要由业务层保存，后续更新同一条评论时使用。首版只写总体 MR Note，不实现行内 Discussion。

### 3.5 `update_merge_request_note`

```python
update_merge_request_note(
    project_id: int,
    mr_iid: int,
    note_id: int,
    body: str,
) -> dict
```

调用：

```text
PUT /projects/:id/merge_requests/:mr_iid/notes/:note_id
```

用途：更新 HomeOps 自己创建的 Review 评论，避免每次任务都新增一条总体评论。

业务层必须保证：

- `note_id` 是之前由 HomeOps Bot 创建并保存的；
- 不更新开发者或其他 Bot 的评论；
- 旧任务不覆盖新 Commit 的 Review 结果。

### 3.6 `set_commit_status`

```python
set_commit_status(
    project_id: int,
    sha: str,
    *,
    state: str,
    context: str = "ai/review",
    description: str | None = None,
    target_url: str | None = None,
    ref: str | None = None,
) -> dict
```

调用：

```text
POST /projects/:id/statuses/:sha
```

首版主要使用：

- Review 执行中：`state="running"`；
- Review 通过：`state="success"`；
- Review 不通过或执行异常：`state="failed"`。

`sha` 必须是本次 Review 的 Commit SHA，不能使用可能已经变化的分支最新 SHA。

### 3.7 `close`

```python
close() -> None
```

关闭底层 `httpx.Client`。可以同时实现 `__enter__/__exit__`，让 Worker 使用：

```python
with GitLabClient(base_url, token) as client:
    ...
```

## 4. 私有辅助方法

首版只保留两个内部辅助方法：

| 方法 | 作用 |
| --- | --- |
| `_handle_api_errors()` | 将 `python-gitlab` 异常转换为脱敏的 `GitLabError` |
| `_run_git(args, *, cwd=None)` | 统一执行 Git 命令、检查超时和返回码，并对输出脱敏 |

MR 列表分页由 `python-gitlab` 的 `iterator=True` 处理，不再手写 `_request` 和 `_get_paginated`。

不需要为首版单独设计复杂的重试框架、响应类型体系或十几个异常类。保留一个 `GitLabError` 基类，再按实际需要区分认证失败、资源不存在和请求失败即可。

所有主动抛出的 `ValueError` 和 `GitLabError` 消息必须使用英文。SDK 或 Git 的原始错误详情可以保留，但由本类添加的包装消息必须使用英文；异常转换继续保留异常链，并在包装前清除 Token 和 Basic 认证信息。

写请求不能盲目自动重试：创建 Note 或设置 Status 超时后，GitLab 可能已经处理成功，应记录失败并由任务恢复逻辑先查询或确认状态。

## 5. “拒绝合入”如何实现

首版不提供下面这种方法：

```text
reject_merge()
```

原因是 GitLab 没有一个仅调用后即可适用于当前项目的通用“拒绝 MR”接口。当前方案分两层：

1. `set_commit_status(..., state="failed")`：在 GitLab 上显示 AI Review 失败状态；
2. 阻塞型 CI Job 查询 HomeOps 的 Review 结果，FAIL、ERROR 或超时时返回非零退出码。

同时项目需要配置：

- 阻塞型 Review Job 自动执行；
- `allow_failure: false`；
- GitLab 项目启用 **Pipelines must succeed**。

因此，`set_commit_status` 是状态展示接口，真正的合并门禁仍由 CI Job 退出码完成，不能仅依赖红色 Status。

## 6. 首版方法清单

最终保留：

| 类别 | 方法 |
| --- | --- |
| 代码拉取 | `checkout_repository` |
| MR 查询 | `get_merge_request`、`list_merge_requests` |
| 评论回写 | `create_merge_request_note`、`update_merge_request_note` |
| 状态回写 | `set_commit_status` |
| 生命周期 | `close`，以及可选的 `__enter__/__exit__` |
| 内部辅助 | `_handle_api_errors`、`_run_git` |

这就是当前 Code Review 首版需要的 GitLab 操作类。行内 Discussion、Note 恢复查询等能力确实可能有用，但等首版主流程跑通后再补，不提前扩大范围。

## 补充：MR 行内评论与评论列表查询方法

为支撑 AI Review 结果回写接口（详见 `gitlab-ai-code-review-design.md` 第 20 节），`GitLabClient` 新增以下方法：

- `list_merge_request_notes(project_id: int, mr_iid: int) -> list[dict[str, Any]]`：分页拉取 MR 全部评论（`merge_request.notes.list(iterator=True)`），用于回写前按隐藏标记查重（实测包含 Discussion 内评论）。
- `create_merge_request_discussion(project_id: int, mr_iid: int, body: str, position: dict[str, Any]) -> dict[str, Any]`：创建行内评论（`merge_request.discussions.create({'body': body, 'position': position})`），`position` 需带 `position_type='text'`、`base_sha`/`start_sha`/`head_sha`（取自 MR `diff_refs`）及 `new_path`/`new_line`。调用方需处理行号不在 diff 时的 `GitLabError` 降级。
