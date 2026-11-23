# AASDS-001 V1.2.1 正式冻结候选稿

**状态：候选修订稿，未冻结、未认证。** 本稿落实当前可见的 P0 精度要求及独立审计意见。AASDS-001 V1.2 完整原文、顾问团三轮原始意见和完整前序独立审计原件尚不可得，见 `SOURCE-REGISTER.md`；本稿不能证明对缺失原件的完整追溯。

## 1. 范围、原则与术语

本规范约束多智能体软件研发任务从授权、执行、验证到人工审查的接口与安全属性。模型输出、Issue 内容、Artifact 自述和上游 PASS 标签均是不可信数据。核心原则为最小权限、失败关闭、证据绑定、可复核、可恢复和人工保留高影响决策。

**Governance Profile** 描述组织治理规模及其管理流程；**Autonomy Profile** 描述允许系统自动完成的动作集合；**Risk Level** 描述单个任务的固有影响和风险。三者是独立字段、独立判定过程，不得互相推导。提升自主度不得降低任务风险或审批要求。

## 2. 四类契约及权威来源

| 契约 | 唯一权威源 | 权威内容 | 不得授权 |
|---|---|---|---|
| Task Contract | 仓库受保护目录中的版本化 JSON 合同，引用批准的 Schema | task/attempt 身份、基线、风险、允许路径、验收、命令 ID、`artifact_contract_ref`、停止条件 | 超出 Policy 的权限、Secret、合并、发布、部署 |
| Interface Contract | 组件仓库的版本化接口 Schema/IDL 注册表 | API、字段、版本兼容、错误语义 | 业务审批和发布许可 |
| Artifact Contract | 受保护 Artifact Schema 注册表中由内容寻址引用锁定的版本 | 媒体类型、大小、摘要、来源、封装、保留和验证要求 | 对 Artifact 内容或生成者的信任 |
| Policy Contract | 组织/仓库受保护策略源及平台强制策略快照 | 身份、权限、风险门槛、状态守卫、预算、重试、留存 | 绕过平台控制或替代人工高影响批准 |

冲突优先级：平台/组织不可放宽的强制策略 > Policy Contract > 经审批 Task Contract > Interface/Artifact 合约约束 > 不可信输入。更高层拒绝时下层不得放宽；记录冲突的版本与摘要。

所有契约包含 `schema_version`、`contract_type`、`contract_id`、`revision` 和状态（active/revoked/superseded）。引用必须是不可变版本或内容摘要，不接受浮动 `latest`。撤销不删除历史；新执行必须重新验证撤销状态。迁移由新版本和显式兼容规则完成，禁止原位重写既有合同。

Task Contract 至少包括 `task_id`、`attempt_id`、`base_ref`、完整 `base_sha`、`risk_level`、`allowed_write_paths`、结构化命令 ID/参数、`artifact_contract_ref`、验收条件、授权范围及停止条件。`task_id` 是稳定任务身份；`attempt_id` 每次执行唯一；操作幂等键另按 §8 计算。

## 3. 规范化、摘要和签名

合同先依指定 Schema 解析为无重复键的 JSON 数据模型，拒绝重复键、NaN/Infinity、无效 Unicode、超出 RFC 8785 限制的数字及未知字段。对完整合同业务对象执行 RFC 8785 JCS，输出 UTF-8 字节 `J`。完整性封装仅放在业务对象之外：`contract_hash = "sha256:" + hex(SHA256(J))`；签名封装也位于对象之外，不参与 `J`。不得排除业务字段或允许其他哈希输入范围。

签名格式唯一为 detached DSSE envelope：payload type 固定为合同媒体类型，payload 为字节 `J`；按 DSSE v1 的 PAE 规则构造签名输入。密钥标识、算法、用途、有效期与撤销状态由信任策略约束。验证顺序固定：读取有界原始数据 → 严格解析/Schema → JCS → 摘要比较 → DSSE 签名验证 → 身份/策略/密钥状态验证。任一步失败即拒绝。版本升级须发布新的 Schema 和测试向量，不得静默改变规范化规则。

## 4. 风险分级与审批

风险维度至少评估：数据敏感性/暴露范围、权限与信任边界变化、生产/用户影响、可逆性及恢复成本、外部副作用/财务法律影响、攻击面与不确定性。每维取下表最高匹配级别；整体等级取所有维度的最大值。未知或证据不足按可能的最高合理等级暂定，并要求人工复核。不得通过治理规模、自主度、测试通过或模型判断降低等级。新发现的风险只允许升级；降级须新评估证据及独立具名审批并形成新合同 revision。

| 等级 | 可判定条件（任一命中即至少此级） | 自动化范围 | 审批、权限及测试门槛 |
|---|---|---|---|
| R0 | 本地临时数据；无敏感信息、外部副作用或信任/权限变化；变更可丢弃且恢复成本可忽略 | 仅 Policy 明列的只读或临时隔离操作 | 自动检查；最小临时权限；相关单元/负面测试 |
| R1 | 受控非生产组件的有限变更；不处理敏感数据、不扩权；回滚已验证且影响局限 | 可在批准的自治配置内实施 | 任务合同与路径/命令门禁；单元、集成及回归测试 |
| R2 | 跨组件、受限/敏感数据、外部网络、权限边界或较高恢复成本；影响对象/边界不确定 | 不得自动扩大授权；实现须由审批限定 | 实施前具名人审；独立验证；安全/集成测试；发布仅 Draft/待审 |
| R3 | 生产、凭证/身份策略、资金/法律、不可逆数据删除、安全关键系统或重大公众影响 | 不得无人值守；自动系统不得执行最终高影响动作 | 人类逐步批准；双人或等效控制按 Policy；专门安全审查、恢复演练；发布/合并/部署均独立人工门禁 |

风险结果对所有 Governance Profile × Autonomy Profile 组合必须相同；后二者只能增加治理步骤或限制动作，不得减弱风险门槛。

## 5. 命令执行与 OS 隔离

任务合同只能引用仓库控制面的命令 ID，并提供结构化参数；不接受 shell 文本。执行器将 ID 映射到只读白名单记录：绝对 executable 路径、经批准的工具映像 digest、参数 Schema、最大输出/运行时限和允许 cwd。实际进程调用必须使用 argv 数组、`shell=false`，不拼接命令字符串。参数需按 allowlist/正则/枚举/数值范围逐项验证，拒绝未知选项、路径逃逸参数、响应文件/配置注入选项及解释器的任意 `-c`/`-e` 代码入口。

白名单固定具体二进制或不可变映像摘要，并在启动前验证文件身份/摘要；不得仅凭 PATH 名称信任。清洁环境仅传入白名单变量，固定 PATH、HOME、TEMP、locale 等必要值，不继承 token、代理认证、SSH agent 或任意用户变量。cwd 必须是隔离根内已验证目录对象。

Windows 上禁止通过 `cmd.exe /c`、`.cmd`、`.bat` 启动不可信参数；禁止 PowerShell `-Command`、`-EncodedCommand` 和任意脚本解释器代码参数。需要脚本时只能运行已审计、只读、版本/摘要固定的脚本入口，使用可执行解释器的绝对路径和分离 argv；脚本本身必须在隔离输入快照中且摘要校验。不得依赖 `CreateProcess` 对命令行字符串的隐式转义作为安全边界；拒绝无法表示为安全 argv 的调用。

OS 沙箱必须独立于 Git Worktree，使用隔离身份/容器或等效内核边界，限制文件系统、进程、网络、资源和凭证。Worktree 只提供 Git 工作目录隔离。

## 6. Worktree 生命周期与归档

每个 worktree 注册唯一 `(repo_id, task_id, attempt_id, canonical_path, gitdir, branch, base_sha)`。状态跃迁只能为：

```text
ACTIVE -> QUIESCED -> ARCHIVED -> VERIFIED -> CLEANUP_APPROVED -> REMOVED
                         |             |                 |
                         +----------> CLEANUP_BLOCKED <---+
```

转移表：

| 转移 | 守卫/动作 | 失败处理 |
|---|---|---|
| ACTIVE→QUIESCED | 停止调度新子进程；终止或等待受管子进程；核验无活动写句柄/锁；冻结该 attempt 写入 | 保持 ACTIVE 或转 CLEANUP_BLOCKED，保留现场 |
| QUIESCED→ARCHIVED | 归档 HEAD/index、已暂存和未暂存 diff、未跟踪文件、ignored 文件清单、worktree 元数据；敏感内容按分类加密存入受控存储，不能安全归档则停止清理 | 保留 QUIESCED 现场并告警 |
| ARCHIVED→VERIFIED | 独立读取归档 manifest 与全部对象，核对 SHA-256、数量、路径、权限、来源；Artifact Contract 校验 | CLEANUP_BLOCKED，保留现场 |
| VERIFIED→CLEANUP_APPROVED | 独立策略检查精确 task/attempt/path/gitdir 所有权、到期和保留规则；审批记录持久化 | 保留现场 |
| CLEANUP_APPROVED→REMOVED | 再核验注册记录/路径/gitdir 对应关系及无写进程；用非强制 Git 原生移除；成功后验证注册表与目录状态 | CLEANUP_BLOCKED，禁止强制删除，保留诊断证据 |

`git worktree remove` 仅在干净、已验证归档且精确归属的注册项上使用；禁止默认 `--force`。`prune` 只可在全仓库 worktree 清单与注册表对账、备份元数据并经独立授权后执行；不得用宽泛过期阈值自动删除未知引用。`repair` 只用于已识别的路径移动/元数据故障，先归档 `.git/worktrees` 元数据并记录前后清单，禁止用于清除异常。并发任务使用不同注册路径、gitdir 和 attempt ID；路径冲突时失败关闭。

## 7. 三信任边界与发布证明

| 作业 | 执行环境/身份 | 权限与输入输出 | 必须验证的证据 |
|---|---|---|---|
| Job A：不可信执行与测试 | 每次任务新建托管/隔离 Runner；无复用持久工作区；低权限身份；OS 沙箱 | `contents:read` 或无 GitHub token；无 OIDC id-token、无写权限、无 secrets；网络禁用/受限；只读基线、限路径临时输出 | 精确 base SHA、命令白名单、受限 Patch/Artifact；A 的 PASS 自述不可信 |
| Job B：可信验证与证明 | Job A 完成后独立新 Runner、独立服务身份/作业环境 | 只读仓库与只读下载输入；无发布写 token；OIDC 仅在所选 attestation 服务要求时短时签发给受信任固定验证器；不可把 A 的工作区挂载为可执行目录 | 重新取基线、校验合同/JCS/摘要、结构化解包、应用 Patch、重跑测试、生成带 source SHA、workflow/ref、run ID、validator digest、artifact digest 的证明 |
| Job C：受限发布 | 第三台新 Runner/独立环境，独立发布身份，受仓库 Rulesets 限制 | 仅必要的短时写权限；不得取得 OIDC 签发权；不得运行 A/B 产生的脚本、二进制、测试或 hook；仅按安全数据解析内容 | 验证 B 的签名 attestation、OIDC issuer/subject/claims、精确 repo/workflow/ref/run/commit/digest；安全解包到全新目录；Rulesets 与目标分支策略实时验证 |

Job 数量不构成隔离证明。必须记录 runner ID/生命周期、主体身份、token permission 快照、网络策略、挂载及 Artifact 流向。Artifact 先限制大小/文件数/压缩比，拒绝绝对路径、`..`、链接、特殊文件、重复/大小写冲突条目；安全解包后按 manifest 重算摘要。Publisher 只解析声明式文本/JSON，不执行 Artifact 内容。

Attestation 采用所选平台支持的不可变协议版本；验证必须固定受信任 issuer、subject repository、workflow identity、ref/event、run attempt、validator 版本、材料和产物 digest。OIDC token 只由可信 Job B 取得且仅用于指定签发端点；不得暴露给 Job A/C。平台不支持所需 claim 或无法配置最小签发权限时，发布资格为 BLOCKED。

GitHub `contents:write` 不限制写入分支。Job C 只能在 Rulesets/branch protection 明确限制允许分支、绕过主体、必需检查和审批后运行；部署前实测规则有效且发布身份不能绕过。规则不可读、无效或权限不足时拒绝发布，保留已验证 Artifact，不尝试提权。发布只可创建/更新 Draft PR；合并、release、tag、部署均独立人工审批。

## 8. 状态、幂等和人工审批

身份字段：`task_id` 稳定表示一个需求；`attempt_id` 表示一次执行；`idempotency_key = SHA256(JCS({repo_id, operation, task_id, contract_revision, base_sha, artifact_digest}))` 表示一次具体外部副作用操作。重试同一操作沿用 key；合同/基线/Artifact 改变则产生新 key 和新 attempt，不改变稳定 task_id。

状态机：

```text
DRAFT -> CONTRACT_VALIDATED -> BASELINE_VERIFIED -> APPROVAL_PENDING
-> IMPLEMENTING -> LOCAL_VERIFIED -> CI_VERIFIED -> AUDIT_PASSED
-> READY_FOR_HUMAN_REVIEW -> MERGED
任意非终态 -> BLOCKED | CANCELLED | EXPIRED | CHANGES_REQUESTED
```

| 跃迁 | 条件与唯一责任主体 | 失败/恢复 |
|---|---|---|
| DRAFT→CONTRACT_VALIDATED | 合同 Schema、版本、签名和策略有效；validator | 错误留在 DRAFT 或 BLOCKED；新 revision 重验 |
| CONTRACT_VALIDATED→BASELINE_VERIFIED | 精确基线存在且与受信 ref 对应；baseline verifier | ref 变化则 EXPIRED，需新 revision |
| BASELINE_VERIFIED→APPROVAL_PENDING | 风险评估完成，产生待审批记录；policy service | 风险未知进入 BLOCKED |
| APPROVAL_PENDING→IMPLEMENTING | 所需具名人审批绑定合同摘要、风险、范围、有效期；scheduler | 拒绝则 CANCELLED；过期则 EXPIRED |
| IMPLEMENTING→LOCAL_VERIFIED | Executor 结束并提交结构化输出；validator 独立校验 Patch 和本地证据 | 代码缺陷 CHANGES_REQUESTED 并新建 attempt |
| LOCAL_VERIFIED→CI_VERIFIED | 新鲜 CI 对同一 commit/SHA、同一测试定义通过 | infra 错误只计 infra retry；测试失败不得伪装 infra |
| CI_VERIFIED→AUDIT_PASSED | 独立安全验证和证据签名均通过；auditor service | 缺证据 BLOCKED，发现缺陷 CHANGES_REQUESTED |
| AUDIT_PASSED→READY_FOR_HUMAN_REVIEW | Publisher 验证 attestation，按 task 唯一索引创建/更新 Draft PR；发布服务 | 发布失败保留状态并按同 key 安全重试或 BLOCKED |
| READY_FOR_HUMAN_REVIEW→MERGED | 人类有权 reviewer 明确批准且 GitHub 保护检查通过 | 被拒绝 CHANGES_REQUESTED；关闭未合并 CANCELLED |
| 任一非终态→CANCELLED/EXPIRED | 具名授权人取消，或合同/审批期限到期 | 不可复活；新请求沿用 task_id、产生新 revision/attempt |

每条转移采用持久化 compare-and-swap 状态版本和唯一约束。重启恢复从持久事件账本重建；无法证明账本连续时 BLOCKED。`AUDIT_PASSED` 是自动证据检查通过；`READY_FOR_HUMAN_REVIEW` 是 Draft PR 已就绪并等待人审；`MERGED` 只由 GitHub merge 事件确认，不由 Agent 声明。

Draft PR 唯一索引为 `(repository_id, task_id)`。Publisher 先查已登记 PR，再核对 bot marker、源分支、base、task_id 和权限；相同 task 的新 attempt 在原 PR 更新分支/描述并保留历史审查上下文。关闭未合并 PR 后状态转 CANCELLED，不自动重开；已合并后 task 完成，重复请求拒绝。找不到/多条冲突 PR 或 PR 所有权不符时 BLOCKED，不新建副本。并发创建通过数据库唯一约束与外部操作幂等账本串行化。

## 9. 预算、修复与基础设施重试

预算由独立调度控制面按 task/attempt 维护，Agent 无权写预算账本。至少字段：`max_repair_attempts`、`max_infrastructure_retries`、token 数、金额、墙钟时间、CPU 时间、内存/磁盘峰值及 Artifact 字节数。初始上限来自 Policy Contract，执行前冻结并绑定合同摘要。

一次 **repair attempt** 是对代码/配置/测试输入作出新的内容摘要后重新验证；仅调度器在 diff/tree digest 改变并分配新 attempt 时计数。一次 **infrastructure retry** 是代码/合同/Artifact 摘要完全不变、因可证明平台/网络/Runner 故障重新启动同一阶段；按唯一 retry event ID 计数。不能确定故障类别时进入 BLOCKED，不得自动分类为免费重试。重启从持久账本恢复；重复事件按唯一键去重；并发计数采用原子事务。

token/金额来自模型网关计量账单，时间/CPU/内存/磁盘来自 runner/cgroup/OS 计量，网络/Artifact 字节来自平台代理或存储服务日志。Agent 自报只作提示，不能作为预算证据。追加预算必须由具名人审批产生签名 amendment，记录前后额度、原因、证据和账单引用；不得覆盖原账。任一预算超限停止新阶段并转 BLOCKED/人工批准。

## 10. 审计日志与留存

每事件 Schema 固定包含：`schema_version`、`event_id`、`task_id`、`attempt_id`、序号、UTC 时间及可信时间源标识、主体身份、事件类型、前后状态、合同 revision/hash、base/commit/run、输入输出摘要、策略版本、判定结果、关联证据 URI 和 `prev_hash`。字段未知时拒绝或进入有版本迁移的隔离队列。

将事件对象按 RFC 8785 JCS 编码成字节 `E`。链摘要唯一计算：`H_i = SHA-256(UTF8("AASDS-AUDIT-v1\0") || uint64_be(len(E)) || E || H_(i-1))`；创世 `H_0 = SHA-256(UTF8("AASDS-AUDIT-GENESIS-v1\0") || stream_id)`。`prev_hash` 必须等于上一事件摘要的十六进制表示；摘要字段与签名封装不递归进入 `E`。

每最多 1000 条或 5 分钟（先到者）产生 checkpoint，内容含 stream_id、首末序号、前后摘要、事件数量和策略版本。由独立 KMS/HSM 中受限审计签名身份对 checkpoint JCS 字节作 detached DSSE 签名；签名身份与日志写入身份分离。checkpoint 立即写入带保留锁/版本保护的独立账户存储，读取回验并记录存储版本。密钥轮换保留旧公钥与生效区间；撤销时验证历史签名时间与撤销策略，紧急撤销后停止签发并人工处置。

恢复时从最近可信外部 checkpoint 验证签名，再验证后续完整序号、链摘要和事件数量；缺口、分叉、回滚或签名失败即 BLOCKED 并保留原件。哈希链本身不能防止同时控制完整存储、签名权和外部副本的管理员重建记录；外部独立控制、审计访问日志和职责分离降低该风险，但不得称绝对不可篡改。保留/销毁期限按数据分类和法律策略配置，销毁须有独立审计事件。

## 11. Webhook 接收

每个平台 Adapter 必须引用其官方签名协议版本和配置。不得假定所有平台使用同一签名头、时间戳或算法。接收端先限制原始 body 大小并保留原始字节；读取协议指定签名元数据但不解析 body；用平台当前及轮换窗口内密钥按官方算法验证原始字节，常时比较。签名无效、缺失、未知 key 或协议版本不支持时拒绝且不解析、不分发。

验签通过后才解析 JSON、校验 schema、平台账户/仓库身份、事件类型和授权，再检查时间窗（仅当平台协议提供受签名保护的时间戳时使用）。时间窗不能替代签名或去重。按平台 delivery ID 建立持久数据库唯一约束；另以稳定业务操作幂等键防不同 delivery 重复同一副作用。Webhook inbox 入库、去重占位和 outbox 工作项采用同一 ACID 事务；唯一冲突返回已处理结果，不重复副作用。工作消费状态和重试计数持久化。

密钥轮换允许受控的新旧密钥重叠窗口，审计生效/撤销时间；泄露时立即撤销并拒绝旧密钥。失败重试遵循平台重试语义和本地有界退避；超过事件保留期后进入人工死信队列，不丢弃原始摘要与验签结果。delivery 去重记录至少保留平台最大重试/重放窗口及最长业务恢复窗口的较大者；具体日数由 Adapter 配置并在运行前验证，不得留空。

## 12. 符合性、版本与声明

符合性基线见 `CONFORMANCE-TESTS.md`。每项结果绑定规范版本、实现/验证器摘要、环境、输入摘要、原始输出及退出码。P0 与测试须双向追踪。映射国际标准不表示认证或完全符合。正式冻结要求：原始来源登记完成或明确接受缺失项、P0 精度审查通过、独立异构审计、批准人签署版本与摘要。本仓库此阶段仅为规范修订候选，不包含机器执行实现。
