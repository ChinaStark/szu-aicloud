---
name: szu-aicloud
description: 使用深圳大学智算平台（深大算力平台、SZU AICloud）时，配置校园登录并复用会话，用 Python 脚本查 GPU 队列、任务和文件存储，协助创建、复制或释放实例，以及通过 SSH 检查训练、归档结果和转发 TensorBoard。
---

# 深圳大学智算平台（SZU AICloud）

平台控制台为 [SZU AICloud](https://console.aicloud.szu.edu.cn/)，算力任务调试入口为 [Task Debug](https://console.aicloud.szu.edu.cn/console/task-debug)。本技能适用于用户自己的授权账号、团队、存储与算力资源。平台界面及内部 API 可能调整，实际操作时以当前页面反馈为准。

## 从哪里开始

以本 SKILL.md 所在目录为根，在这里运行命令，或将脚本路径替换为绝对路径。脚本均可独立运行。首次安装、修改配置、换账号和排错见 [README](README.md)。使用 Python 3.10+，缺少依赖时在合适的环境执行 `python -m pip install -r requirements.txt`。只有 SKILL.md 时请安装完整技能目录。

| 请求 | 优先选择 |
| --- | --- |
| 首次登录、诊断、列出集群 | [scripts/aicloud_cas_client.py](scripts/aicloud_cas_client.py) |
| 分配状态、任务列表、按名称或多个 ID 查询 | [scripts/check_task_status.py](scripts/check_task_status.py) |
| 查看存储、挂载点、文件名与大小 | [scripts/list_storage.py](scripts/list_storage.py) |
| 新建、复制、停止、释放 | 当前已授权的控制台或已核对的实际接口。随包脚本仅支持认证和查询 |
| 训练进度、GPU、日志、断点恢复 | 已分配实例的 SSH 和已授权的共享目录 |

## 登录与会话复用

- 先用已有系统会话、浏览器会话或 SSH。普通脚本查询本身就会检查会话，已有明确查询目标时直接运行对应命令即可。不要在轮询循环中调用 `login`、`login --renew` 或 `--cas-once`。
- 首次设置可执行 `python scripts/aicloud_cas_client.py init`，仅创建空白个人配置 `~/.config/szu-aicloud/config.yaml`。让用户在本机填写 [模板](config.example.yaml) 的 `username`、可选 `password` 和可选 `cluster_id`，或由本人在交互终端输入密码。不要读取或回显个人 YAML 正文、账号密码、Token、Cookie、CAS ticket、SSH 私钥或包含认证信息的网络记录。
- `doctor` 离线检查配置是否填写和凭据库可用性。`login` 首次登录后只把已验证的 Token 存入系统凭据库。现有环境变量 `SZU_AICLOUD_TOKEN` 优先于该缓存。`status` 仅检查已有会话。切换 YAML 不会切换已缓存账号，换账号请先按 README 清除旧会话。
- 401、403、认证页重定向、验证码或二次验证出现时停止自动认证，区分会话过期与权限不足。仅在确认会话过期并获授权后使用 `login --renew` 一次。浏览器登录由用户在 [官方控制台](https://console.aicloud.szu.edu.cn/) 完成，网页会话和脚本会话相互独立。
- 现有任务的 SSH 可用时无需反复请求平台。需要查询队列或用户指定脚本方式时，使用以下命令，只返回任务所需字段。

```bash
python scripts/aicloud_cas_client.py doctor
python scripts/aicloud_cas_client.py status
python scripts/aicloud_cas_client.py clusters
```

## 任务查询

用 `clusters` 的集群 ID，或使用个人配置内的默认集群。任务列表默认第一页，最多 100 条。批量任务 ID 共用一个会话，查到目标即止。重名按 ID 区分。核对团队、名称、创建时间和 GPU 规格。退出码 3 表示有 ID 未命中，查看 `missing_ids`，不可据此认定实例已释放。

```bash
python scripts/check_task_status.py --cluster-id CLUSTER_ID
python scripts/check_task_status.py --cluster-id CLUSTER_ID --job-id JOB_ID_1 JOB_ID_2
python scripts/check_task_status.py --cluster-id CLUSTER_ID --name "EXPERIMENT_NAME"
```

页面状态的常见含义如下。

| 平台状态 | 判断 |
| --- | --- |
| `Queuing` 且 `startedTime=0` | 尚未分配算力，等待调度。 |
| `Running` 且 `startedTime` 非零 | 实例已启动，可进一步核实 GPU 与训练进程。 |
| 停止、失败或结束状态 | 检查实际退出原因、已保存结果及是否仍占用算力。 |

平台 Running 说明实例正在运行。模型训练是否正在进行，应通过实例内部的进程、训练日志、checkpoint 和 GPU 状态共同判断。

## 新建或复制算力任务

1. 使用当前控制台的新建任务表单或来源任务的「复制」操作。复制最近一次任务时按创建时间降序定位来源，并核实名称、ID、团队和状态。
2. 核对用户授权的集群、团队或计费归属、镜像、GPU 规格及卡数、CPU/RAM、挂载位置、启动命令、运行时限、重试配置。如果规格、预算或数据输出位置存在会显著改变任务的歧义，先确认这些字段。
3. 给不同实验使用独立名称和持久化输出目录。确认启动命令所用路径在容器内实际存在，并且 checkpoint、日志和评测结果保存在可跨实例读取的共享存储中。
4. 草稿和预览阶段不提交。用户已授权提交具体任务时，使用正常的创建按钮或当前页面已核实的创建接口。API 方式应通过正常已登录会话确认当前请求结构，采用与表单一致的参数；不要猜测修改接口或复制认证信息。
5. 提交一次后核查平台返回的任务 ID 和状态。网络超时等不明确结果，先查列表、任务名称、团队和创建时间，避免重复提交，占用重复 GPU 或配额。

## 文件存储与共享目录

文件浏览界面用于确认可用的存储、挂载路径和目录。默认只列出用户指定目录的直接子项，报告文件名、类型、大小和更新时间；需要全量遍历时按用户的范围执行。区分平台挂载路径与存储相对路径，不假设不同实例具有相同挂载。

在已有 SSH 的实例内，可以用 `ls`、`find`、`stat` 及 `df -h` 检查持久目录和运行空间。上传、下载、修改和删除都应在用户授权的路径及范围内进行。

先列存储 ID 和挂载点，再按用户指定范围查询。目录支持相对存储根的路径和对应的完整挂载路径。文件代理使用独立临时授权，脚本只对指定目录请求授权，不扩大范围。目录授权失败时，检查已授权的控制台或已有 SSH。

```bash
python scripts/list_storage.py
python scripts/list_storage.py --storage-id STORAGE_ID --path experiments/run01/logs --limit 20
```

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
