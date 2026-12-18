# SZU AICloud Skill

面向深圳大学智算平台（SZU AICloud）的轻量级 Agent Skill，让 AI 编程助手协助管理算力任务、实验运行和共享文件。核心功能集中在一个 [SKILL.md](SKILL.md) 中。

A single-file Agent Skill for scheduling GPU experiments and managing jobs on the Shenzhen University AICloud platform.

## 功能

| 功能 | 说明 |
| --- | --- |
| 算力任务 | 查询、创建、复制、等待调度及释放任务 |
| 登录与会话复用 | 首次校园统一身份认证、恢复会话、批量查询任务、复用有效 Token |
| 文件存储 | 查看共享文件目录、核对挂载及保存路径 |
| 实验运行 | SSH 接入、环境检查、GPU 状态监控及实验调度 |
| 实验归档 | 训练日志、验证记录、checkpoint 和断点恢复 |
| TensorBoard | 通过 SSH 映射实验的监控服务 |

## 算力实验工作流程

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

## 安装

### Codex

将仓库克隆到 Codex 的个人技能目录。技能目录不存在时先创建它，并确认目标 `szu-aicloud` 目录未安装其他版本。

Linux / macOS

```bash
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills"
git clone https://github.com/ChinaStark/szu-aicloud.git "${CODEX_HOME:-$HOME/.codex}/skills/szu-aicloud"
```

Windows PowerShell

```powershell
$skills = Join-Path $env:USERPROFILE '.codex/skills'
if ($env:CODEX_HOME) { $skills = Join-Path $env:CODEX_HOME 'skills' }
New-Item -ItemType Directory -Force -Path $skills | Out-Null
git clone https://github.com/ChinaStark/szu-aicloud.git (Join-Path $skills 'szu-aicloud')
```

也可直接下载 [SKILL.md](SKILL.md)，将其放在 `skills/szu-aicloud/` 目录下。重新启动或刷新支持技能的客户端后，通过 `$szu-aicloud` 调用。

## 使用示例

在支持 Agent Skills 的助手中输入如下请求，并按需提供任务 ID、实验配置和已有授权会话。

```text
$szu-aicloud 查询我指定的算力任务是否已分配 GPU。
$szu-aicloud 复制最近一个训练任务，只修改 GPU 规格与实验名称。
$szu-aicloud 检查任务中的共享目录及可用磁盘空间。
$szu-aicloud 每 30 分钟查看实验，异常或完成时通知我，完成后归档结果并释放实例。
$szu-aicloud 将该实验的 TensorBoard 映射到本机端口。
```

## 会话与认证

1. 打开 [深大智算控制台](https://console.aicloud.szu.edu.cn/)。如果尚未登录，由用户在校园统一身份认证（CAS）页面完成登录。
2. 返回控制台，确认能查看算力任务列表，以及当前团队、集群和可用资源。
3. 在支持 Agent Skills 的客户端输入 `$szu-aicloud 检查当前登录状态并查询我的算力任务`。
4. 助手复用已有浏览器会话或用户授权的有效平台 Token。任务获得 GPU 后，通过详情页提供的 SSH 命令接入实例。

技能本身不保存登录凭据。

- 平台 Token 仅在用户授权的有效会话内使用。队列轮询不触发自动 CAS 重登。
- 定时监控优先读取 SSH 下的训练日志、checkpoint 和 GPU 状态。
- 创建任务、释放实例和清理 checkpoint 按用户指定的资源及授权范围执行。

## 文件结构

```text
szu-aicloud/
├── SKILL.md  # 统一技能说明与只读 API 示例
├── README.md # 使用说明
└── LICENSE   # MIT 许可证
```

此技能不依赖专用后端服务。可选 API 示例使用 Python `requests`，SSH 管理依赖本机已有的 SSH 客户端和用户的授权密钥。

该项目为社区维护的 Agent Skill。平台界面和 API 以当前控制台为准。

## License

MIT © 2026 ChinaStark
