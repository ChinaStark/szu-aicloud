# SZU AICloud Skill

用 Codex 或 Python 查询深圳大学智算平台的算力任务和共享存储。一次登录后，多条命令可以复用同一个平台会话。

**第一次使用**请下载完整仓库。[SKILL.md](SKILL.md) 供助手读取，[scripts/](scripts/) 中的三个程序可独立运行。只复制 SKILL.md 会缺少登录和查询命令。

| 我想做什么 | 入口 |
| --- | --- |
| 用校园账号登录，检查和清除本机会话 | [aicloud_cas_client.py](scripts/aicloud_cas_client.py) |
| 查队列、按名称定位任务、批量查多个 ID | [check_task_status.py](scripts/check_task_status.py) |
| 查看有权访问的存储、挂载点和目录内容 | [list_storage.py](scripts/list_storage.py) |
| 复制、新建或释放任务，SSH 接入和 TensorBoard 转发 | [SKILL.md](SKILL.md) 中的控制台和 SSH 操作流程，需按授权执行 |

## 1. 安装

准备 Git 和 Python 3.10+。已下载 ZIP 的用户解压后进入含 `SKILL.md` 的目录，直接执行安装依赖的命令即可。以下命令均在本机运行。若使用虚拟环境，后续命令和 Codex 需使用同一 Python 环境。

**Windows PowerShell**

```powershell
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skill = Join-Path $homeDir 'skills/szu-aicloud'
git clone https://github.com/ChinaStark/szu-aicloud.git $skill
Set-Location $skill
python -m pip install -r requirements.txt
python scripts/aicloud_cas_client.py init
notepad "$HOME\.config\szu-aicloud\config.yaml"
```

**Linux / macOS**

```bash
skill="${CODEX_HOME:-$HOME/.codex}/skills/szu-aicloud"
git clone https://github.com/ChinaStark/szu-aicloud.git "$skill"
cd "$skill"
python3 -m pip install -r requirements.txt
python3 scripts/aicloud_cas_client.py init
nano "$HOME/.config/szu-aicloud/config.yaml"
```

已有 Git 安装时，在技能目录运行 `git pull --ff-only`，再安装依赖。旧版只有一个 Markdown 文件时，将完整仓库解压到技能目录，确认同一级可见 `SKILL.md`、`config.example.yaml`、`requirements.txt` 和 `scripts/`。下文统一用 `python`，系统只有 `python3` 时请替换命令名。

## 2. 登录信息放哪里

`init` 将[空白模板](config.example.yaml)复制到用户目录，已有文件不会覆盖。**只编辑个人配置**。

| 系统 | 默认个人配置 |
| --- | --- |
| Windows | `%USERPROFILE%\.config\szu-aicloud\config.yaml` |
| Linux / macOS | `~/.config/szu-aicloud/config.yaml` |

```yaml
username: '你的校园统一身份认证账号'
password: ''  # 留空时，登录命令会在终端隐藏输入。也可以在个人文件内填写校园密码。
cluster_id: ''  # 第一次留空，登录后用 clusters 查询
```

- 使用校园统一身份认证账号。SSH 用户名、私钥和其他服务的 API Key 均不填在这里。用引号保留学号前导零。单引号字符串里的一个单引号要写成两个单引号。
- **把密码填入 YAML 会以明文保存。** 建议保留空字符串，在本人终端输入。请勿在聊天、仓库、共享盘或任务日志中粘贴密码、Cookie 和 Token。Windows 用户应核对文件安全属性，限制其他用户读取。Linux / macOS 用 `chmod 600 ~/.config/szu-aicloud/config.yaml`，`init` 创建时已设置该权限。
- 也可以完全跳过 `init`，直接在交互终端运行 `login`，按提示输入账号和密码。集群可通过 `--cluster-id` 指定。
- 需要更换路径时，读取顺序为 `--config 文件路径`、环境变量 `SZU_AICLOUD_CONFIG`、默认个人路径。旧版的项目 `.env` 文件不会被自动读取。程序不会写回密码。

## 3. 第一次登录

```bash
python scripts/aicloud_cas_client.py doctor
python scripts/aicloud_cas_client.py login
python scripts/aicloud_cas_client.py status
python scripts/aicloud_cas_client.py clusters
```

`doctor` 在本地显示配置路径、字段是否已填、系统凭据库是否可用，不显示字段值。首次 `login` 使用正常的校园认证表单，验证平台会话成功后，仅将平台 Token 保存到当前操作系统用户的凭据库。`status` 成功时显示“平台会话有效”。`clusters` 返回集群的 `id` 和 `name`。把所需的 `id` 填入个人 YAML 的 `cluster_id`，之后可以直接查任务。

**会话如何复用**

```mermaid
flowchart LR
    A[查询命令] --> B{已有平台 Token?}
    B -->|有| C[请求任务或存储接口]
    B -->|无| D[停止并提示登录]
    D --> E[本人运行 login]
    E --> F{平台验证通过?}
    F -->|是| G[保存到系统凭据库]
    G --> A
    F -->|否| H[停止并检查校园认证]
    C -->|失效或无权限| H
    C -->|成功| I[仅输出所需字段]
```

- 命令优先使用受信环境已注入的 `SZU_AICLOUD_TOKEN`，其次使用系统凭据库。Windows 使用凭据管理器，macOS 使用钥匙串，Linux 使用 Secret Service。普通查询和 `status` 只使用已有会话。已有 Token 时，`login` 也会先验证并复用。
- 每个系统用户共用一个缓存槽。**换账号**时先清除环境 Token，再运行 `python scripts/aicloud_cas_client.py logout`，修改个人配置后运行 `login`。切换 YAML 路径不会切换已缓存的身份。
- **会话到期**时，确认原因后手动运行 `python scripts/aicloud_cas_client.py login --renew`。只有经过平台验证的新 Token 才会替换旧缓存。不要在轮询脚本中重复运行登录命令。
- **退出本机缓存**用 `python scripts/aicloud_cas_client.py logout`。该命令只清除本机凭据库中的平台 Token。已填入 YAML 的密码、浏览器会话、环境变量和远端任务均保持原状。
- 在没有系统凭据库的终端，可以运行 `python scripts/aicloud_cas_client.py clusters --cas-once` 或 `python scripts/check_task_status.py --cluster-id CLUSTER_ID --cas-once`。每次显式指定该参数都会独立登录一次，进程退出即丢弃会话，仅适合临时单次查询。

## 4. 日常使用

以下大写 ID、名称和路径请替换成自己有权访问的实际值。三个脚本都支持 `--help`。

### 查任务和排队状态

```bash
# 已设置 cluster_id 时，列出第一页，最多 100 个任务
python scripts/check_task_status.py
# 未设置默认集群时，传入 clusters 返回的 id
python scripts/check_task_status.py --cluster-id CLUSTER_ID
# 用同一个会话分页查多个 ID，也可只传一个
python scripts/check_task_status.py --job-id JOB_ID_1 JOB_ID_2
python scripts/check_task_status.py --name "EXPERIMENT_NAME"
python scripts/check_task_status.py --all
```

输出 JSON 包含 `cluster_total`、`jobs`、`missing_ids`。同名任务会提示按 ID 查询。返回码 0 表示查询成功，1 表示配置、认证或接口异常，2 表示参数错误，3 表示部分或全部指定 ID 未找到。任务 `Queuing` 表示等待资源。`Running` 且有开始时间表示实例已启动，训练是否实际进行还需核对 SSH 下的训练日志与 GPU 进程。

### 查共享文件

```bash
# 先看 storage_id 和 mount_path
python scripts/list_storage.py
# 指定一个存储，只列该目录的直接子项
python scripts/list_storage.py --storage-id STORAGE_ID --path / --limit 20
python scripts/list_storage.py --storage-id STORAGE_ID --path experiments/run01/logs --all
```

`--path` 可使用相对存储根的路径或列表返回的完整 `/share/...` 挂载路径。`--all` 仅翻完当前目录的全部页。文件代理授权单独申请，限定为目标目录，仅在当前进程中使用。脚本不下载、删除或改写文件。

### 在 Codex 中调用

安装后重新加载技能或开启新会话。在同一台机器、同一系统用户下完成一次登录后，可以直接输入以下请求。

```text
$szu-aicloud 查看我当前集群里的任务，列出名称、ID、GPU 规格和状态。
$szu-aicloud 查询这两个任务的状态，只查一次，不重新登录。
$szu-aicloud 列出这个存储下 experiments/run01/logs 的前 20 项。
$szu-aicloud 用已有 SSH 连接确认训练进度，并把 TensorBoard 映射到本机。
$szu-aicloud 按最近的任务准备一个 H100 任务草稿，先给我核对配置。
```

如仅使用网页，通过[智算控制台](https://console.aicloud.szu.edu.cn/)完成校园登录后，可让助手操作已有的授权浏览器会话。Python 脚本和浏览器会话相互独立。脚本不会读取浏览器 Cookie。需要验证码或二次验证时，请在官方页面完成并继续使用网页。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 找不到 `scripts/...` 或缺少 Python 模块 | 进入完整技能目录，用同一 Python 执行 `python -m pip install -r requirements.txt` |
| YAML 解析失败或账号前导零丢失 | 用 UTF-8 保存，三个字段都写成引号包围的字符串，运行 `doctor` |
| 有 YAML，查任务仍提示没有会话 | 本人先执行一次 `login`，或单次查询显式使用 `--cas-once` |
| HTTP 401、403、登录跳转 | 先查 `status`。核对当前账号、团队和访问权限，确认过期后再更新一次会话。遇到挑战时停止重试 |
| `status` 成功，文件列表失败 | 核对存储 ID、目录和文件代理权限。可使用正常控制台文件浏览器或已授权 SSH，保留原有权限范围 |
| 旧版脚本能用，当前接口结构变化 | 以当前控制台反馈为准。反馈问题只附命令名、状态码和已脱敏的现象 |

## 实验调度流程

```mermaid
flowchart TD
    A[用户提出实验任务] --> B{控制台会话有效?}
    B -->|是| D[复用浏览器会话或授权 Token]
    B -->|否| C[用户完成校园 CAS 登录]
    C --> D
    D --> E[核对团队、集群与任务]
    E --> F[查询、创建或复制任务]
    F --> G{GPU 是否已分配?}
    G -->|等待中| H[按约定间隔批量查询]
    H --> Q{查询会话有效?}
    Q -->|是| G
    Q -->|失效| R[通知用户恢复登录]
    R --> H
    G -->|已分配| I[通过任务详情 SSH 接入]
    I --> J[启动或恢复实验]
    J --> K[读取日志、GPU 与 TensorBoard]
    K --> L{达到实验目标?}
    L -->|未完成| K
    L -->|已完成| M[核验结果并保存到共享存储]
    M --> N{本实例还有待运行实验?}
    N -->|有| J
    N -->|无| O[按授权释放实例]
    O --> P[确认回收并结束监控]
```

## 开发与验证

```bash
python -m unittest discover -s tests -v
```

测试使用临时配置和模拟响应，不访问真实校园账号、系统凭据库或在线平台。该项目由社区维护，学校平台的认证表单、接口和权限策略可能变化。

[MIT License](LICENSE) © 2026 ChinaStark
