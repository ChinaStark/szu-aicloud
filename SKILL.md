---
name: szu-aicloud
description: 管理深圳大学智算平台（SZU AICloud）的登录与会话复用、算力任务、文件存储、SSH、TensorBoard 和 GPU 实验调度。适用于首次登录、恢复登录会话、新建、复制、查询、启动、恢复、监控及释放任务，以及检查平台共享目录和归档训练结果。
---

# 深圳大学智算平台（SZU AICloud）

平台控制台为 [SZU AICloud](https://console.aicloud.szu.edu.cn/)，算力任务调试入口为 [Task Debug](https://console.aicloud.szu.edu.cn/console/task-debug)。本技能适用于用户自己的授权账号、团队、存储与算力资源。平台界面及内部 API 可能调整，实际操作时以当前页面反馈为准。

## 登录与会话复用

### 首次登录或恢复会话

1. 打开 [平台控制台](https://console.aicloud.szu.edu.cn/)，检查能否进入算力任务列表。如果已有可用的登录会话，直接使用。
2. 若页面跳转到学校统一身份认证（CAS），由用户在正常登录页面完成校园账号验证、验证码或其他身份验证，返回智算平台。
3. 确认任务列表可以加载，核对当前团队和集群。用户可以切换到有权使用的团队或集群，随后按请求查询、创建或复制任务。
4. 如果用户已经通过授权方式提供了有效的平台 Token，可以在内存中建立 `requests.Session()`，使用下面的只读任务查询验证可用性。使用现有浏览器会话时，可直接操作页面，无需额外取得 Token。
5. 对已运行的实例，读取任务详情提供的 SSH 命令。后续训练监控优先使用同一实例的 SSH 与共享存储，只有查询排队状态、提交平台操作等确实需要控制台时才重新访问平台。

### 定时任务与认证失效

- 优先使用已登录的浏览器会话。自动化在任务获得实例后优先复用 SSH 连接，通常可以直接从训练日志、GPU 状态与共享文件判断进度。
- 同一批平台请求复用一个 HTTP Session 和有效平台 Token。一次读取多个任务时，批量查询任务列表，避免逐个任务重新认证。
- 定时任务不要把校园 CAS 登录放在轮询循环中。没有有效会话、遇到 401/403、验证码、账号挑战或认证页跳转时，停止自动认证重试，交给用户通过正常登录页面恢复会话。
- Token、Cookie、CAS ticket、账号密码、SSH 私钥和私有配置只能通过用户授权的安全方式使用。使用内存会话，避免把秘密写入公开技能、代码、日志、命令参数、聊天或 Git 仓库。平台 Token 与文件代理 Token 的用途和有效期各自独立。
- 读取任务状态或文件时只返回任务和文件所需字段。不要导出包含认证头或 Cookie 的网络记录。

## 任务查询

先根据任务 ID、所属团队、集群、名称和创建时间识别目标。同名任务优先用 ID 区分。

页面状态的常见含义如下。

| 平台状态 | 判断 |
| --- | --- |
| `Queuing` 且 `startedTime=0` | 尚未分配算力，等待调度。 |
| `Running` 且 `startedTime` 非零 | 实例已启动，可进一步核实 GPU 与训练进程。 |
| 停止、失败或结束状态 | 检查实际退出原因、已保存结果及是否仍占用算力。 |

平台 Running 说明实例正在运行。模型训练是否正在进行，应通过实例内部的进程、训练日志、checkpoint 和 GPU 状态共同判断。

### 可选的只读 API 查询

已观察到任务调试列表使用如下只读查询接口（HTTP 方法为 POST）。

```text
POST https://console.aicloud.szu.edu.cn/gateway/training/api/v1/job/debug/action/page
Content-Type: application/json
token: <current in-memory platform token>
```

```json
{
  "pageNum": 1,
  "pageSize": 100,
  "jobType": "training",
  "jobSubTypes": "training-debug,notebook-job,teaching-notebook-job",
  "clusterId": "<cluster ID from the current console>"
}
```

响应通常含 `message.code`（0 表示成功）与 `data.list`、`data.total`。任务条目可从 `id`、`jobName`、`state`、`startedTime`、`powerConfName` 和 `createTime` 识别。以下示例接收已有的 `requests.Session` 对象和内存中的 Token，查询多个 ID 时只遍历一次分页列表。

```python
def find_jobs(session, token, cluster_id, job_ids):
    wanted = {str(job_id) for job_id in job_ids}
    found = {}
    page = 1
    while wanted - found.keys():
        response = session.post(
            "https://console.aicloud.szu.edu.cn"
            "/gateway/training/api/v1/job/debug/action/page",
            headers={"token": token},
            json={
                "pageNum": page,
                "pageSize": 100,
                "jobType": "training",
                "jobSubTypes": "training-debug,notebook-job,teaching-notebook-job",
                "clusterId": cluster_id,
            },
            timeout=20,
            allow_redirects=False,
        )
        if response.status_code != 200:
            raise RuntimeError("Task query unavailable; check the existing session")
        result = response.json()
        if result.get("message", {}).get("code") != 0:
            raise RuntimeError("Platform task query failed")
        data = result["data"]
        items = data["list"]
        for job in items:
            job_id = str(job["id"])
            if job_id in wanted:
                found[job_id] = {
                    key: job.get(key)
                    for key in ("id", "jobName", "state", "startedTime", "powerConfName")
                }
        if not items or page * 100 >= int(data["total"]):
            break
        page += 1
    return found
```

如果当前 Session 不可用，继续使用有效的 SSH、已保存日志或浏览器会话核实状态。该示例不要求获取、导出或新建登录凭据。

## 新建或复制算力任务

1. 使用当前控制台的新建任务表单或来源任务的「复制」操作。复制最近一次任务时按创建时间降序定位来源，并核实名称、ID、团队和状态。
2. 核对用户授权的集群、团队或计费归属、镜像、GPU 规格及卡数、CPU/RAM、挂载位置、启动命令、运行时限、重试配置。如果规格、预算或数据输出位置存在会显著改变任务的歧义，先确认这些字段。
3. 给不同实验使用独立名称和持久化输出目录。确认启动命令所用路径在容器内实际存在，并且 checkpoint、日志和评测结果保存在可跨实例读取的共享存储中。
4. 草稿和预览阶段不提交。用户已授权提交具体任务时，使用正常的创建按钮或当前页面已核实的创建接口。API 方式应通过正常已登录会话确认当前请求结构，采用与表单一致的参数；不要猜测修改接口或复制认证信息。
5. 提交一次后核查平台返回的任务 ID 和状态。网络超时等不明确结果，先查列表、任务名称、团队和创建时间，避免重复提交，占用重复 GPU 或配额。

## 文件存储与共享目录

文件浏览界面用于确认可用的存储、挂载路径和目录。默认只列出用户指定目录的直接子项，报告文件名、类型、大小和更新时间；需要全量遍历时按用户的范围执行。区分平台挂载路径与存储相对路径，不假设不同实例具有相同挂载。

在已有 SSH 的实例内，可以用 `ls`、`find`、`stat` 及 `df -h` 检查持久目录和运行空间。上传、下载、修改和删除都应在用户授权的路径及范围内进行。

已观察到的存储 API 如下，可作为现有会话内只读查询的参考。接口使用当前页面的集群与存储标识，不使用固定的个人配置。

| 方法与路径 | 用途 |
| --- | --- |
| `POST /gateway/foundation/api/v1/cluster/action/list` | 可用集群列表。 |
| `POST /gateway/foundation/api/v1/buckets/team-user-storage/action/page` | 团队或用户存储分页，参数包括 `clusterId`、`pageNum`、`pageSize`。 |
| `GET /gateway/file-proxy/api/v1/list` | 文件代理目录列表。使用已有有效文件代理授权，并提供页面实际使用的存储标识和目录。 |

已观察到的文件列表参数包含 `bucketName`、`storageType`（文件系统使用 `filesystem`）、`dir`、`pageNumber`、`pageSize`、`region`，响应列表字段为 `data.fileList` 与 `data.totalCount`。文件代理使用独立 Bearer Token，优先复用当前文件浏览会话的授权。如需与平台交换文件代理授权，应使用当前页面的正常授权流程及用户允许的路径范围。

## SSH 与运行环境

任务启动后，在任务详情里读取平台提供的 SSH 接入命令。直接使用该命令的任务主机、代理方式、用户名和本机私钥路径。

例如，平台若提供 SOCKS5 SSH 入口，命令结构可为：

```bash
ssh -i <private-key-path> \
  -o ProxyCommand='ncat --proxy-type socks5 --proxy <proxy-host>:<proxy-port> %h %p' \
  <ssh-user>@<task-host>
```

将占位符替换为当前任务详情的实际值。使用本机用户已授权的 SSH 密钥及现有主机密钥验证机制。若 SSH 连接失败，检查任务是否已获得实例、代理地址及身份，避免连续认证重试。

连接后确认 `hostname`、工作目录、模型和数据路径、已有 Python 环境与 GPU。可先运行只读检查：

```bash
hostname
nvidia-smi --query-gpu=index,name,memory.used,memory.total,utilization.gpu --format=csv
nvidia-smi --query-compute-apps=pid,used_gpu_memory --format=csv
df -h
```

同一 GPU 上的已有计算进程应按用户授权处理。空闲显存和 GPU 利用率是当前瞬间的状态，需结合进程身份和实验配置判断能否启动新作业。训练命令优先复用已验证环境与框架，先做相关的小规模预检，保持实验参数与用户要求一致。

## 实验调度、日志与恢复

- 为每个实验记录唯一的 run 名称、任务 ID、SSH 主机、启动命令、配置、日志路径、checkpoint 路径和停止条件。在共享存储中保存启动回执和状态，以便实例到期后在另一授权实例恢复。
- 并行或自动排队时先检查是否已经有对应实验在运行。共享目录上的文件锁和启动回执可防止两个调度器同时启动同一实验。
- 按用户指定的间隔监控，默认只在失败、需要操作或完成时通知。已确认的 SSH 进度足以处理的情况，无需每次请求平台 API。
- 读取实际完成的 optimizer step、训练/验证指标、运行时间、内存、OOM 和退出码。进度条、内部 worker 编号和计时字段可能混杂在日志中。
- 同步确认配置中的训练上限、验证和保存频率。成功达到目标时，核验最后 checkpoint 和完整验证记录；进程已经退出或计划到期不自动等同于训练成功。
- 需要恢复训练时，使用同一实验最新完整的 checkpoint，核验模型、优化器、训练状态、数据加载状态与配置。记录恢复位置及是否发生优化器重置。不要启动重复的恢复任务。
- 仅按用户指定的 checkpoint 保留策略清理。先确认应保留的 checkpoint 和评测结果完整且可访问，验证将删除的实际路径位于对应实验目录内。正在训练的实验应保留可用于安全恢复的 checkpoint，除非用户明确指定其他方案。

### TensorBoard

在实验实例上使用已有 TensorBoard 环境，指向该实验的持久日志目录，仅监听服务器本机地址。例如：

```bash
tensorboard --logdir <run-logdir> --host 127.0.0.1 --port <remote-port>
```

通过现有 SSH 接入方式将端口映射到本机；为不同实验分配不同本地端口。检查 HTTP 响应和 `/data/logdir`，确认链接确实指向目标实验。实例结束后只停止本次建立的后台 TensorBoard 或 SSH 隧道。不要改动已有其他实验的服务。

## 实验完成与释放算力

用户要求在任务完成后释放资源时，把释放纳入调度的停止条件。

1. 确认本实验达到目标步数或用户要求的任务终点，完成相关验证并核验保存文件、必要的运行日志和 checkpoint。先归档到持久存储或用户指定本机位置。
2. 检查该实例没有其他仍需运行的用户授权任务或计算进程。若要继续排队中的实验，可在授权范围内调度到该空闲实例。
3. 对无需继续使用的实例，使用当前有效的已登录控制台会话，按确切任务 ID 执行正常的停止或释放操作。用户已授权完成后释放指定实例时，可按该授权执行，不需要重复申请同一权限。
4. 通过平台状态核验实例已结束且不再占用算力，记录释放回执和时间。容器内进程退出和 GPU 利用率为零只能说明作业状态。平台是否已回收实例需由平台状态确认。
5. 若无有效平台会话，保留已经完成的结果，通知用户登录或授权后续释放。避免通过不断重新认证处理会话失效。全部授权任务完成与释放状态确认后，停止相应的监控任务。

## 输出

按任务需求返回必要的任务 ID、当前状态、训练步数或验证结果、可访问的日志和 checkpoint 路径、TensorBoard 地址或释放回执。在公开报告和开源材料中使用通用占位符，不包含个人账号、内部任务 ID、私钥、Token、实验数据和专属路径。
