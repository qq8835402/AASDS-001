# 工程符合性测试基线

状态：测试规范，不是实现或测试运行报告。所有 CT 都必须保存输入/环境摘要、命令/执行器版本、原始输出、退出码及证据摘要；任何 BLOCKED/SKIPPED 均不得计 PASS。环境中没有实现时结果为 NOT_RUN。

## 测试定义

| ID | 条款/P0 | 输入与环境 | 执行方法 | 预期结果与负面断言 | 证据产物 | 通过标准 |
|---|---|---|---|---|---|---|
| CT-01 | §2–3/P0-01 | 合同缺字段、未知字段、重复键、撤销版本 | Schema/JCS 验证器逐例运行 | 每例拒绝；不得生成有效 hash/审批状态 | 输入摘要、字段错误、退出码 | 全部拒绝且错误定位稳定 |
| CT-02 | §3/P0-08 | RFC 8785 官方测试向量、键顺序等价 JSON、Unicode/数字边界 | 独立 JCS 实现对照规范向量计算字节和 SHA-256 | 等价对象相同；违规数字/无效 Unicode 拒绝 | 向量版本、规范化字节摘要、结果 | 全部官方向量匹配且摘要完全相同 |
| CT-03 | §3/P0-08 | 合法/错误/过期/撤销密钥 DSSE envelope | 使用测试密钥在隔离环境验证 | 仅合法信任链通过；payload 改一字节即拒绝 | 公钥指纹、envelope 摘要、验证器摘要 | 有效例通过，全部负例拒绝 |
| CT-04 | §4/P0-01 | 全部风险维度边界样本 × Governance Profile × Autonomy Profile | 风险判定函数表驱动运行 | 取最高因子；未知升级；自治/治理变化不得降风险 | 决策表、每组合输出 | 组合中同一任务风险完全一致，门槛不降低 |
| CT-05 | §5/P0-02 | 未知 executable、恶意 argv、shell 元字符、`-c`、response file、危险开关 | 调度器执行入口负面测试 | 非白名单拒绝；shell shim 不启动；不继承额外环境 | 调用审计、进程树、环境白名单摘要 | OS 进程记录证明 shell=false、exe 固定、cwd 在根内；所有恶意例拒绝 |
| CT-06 | §5/P0-02/03 | Windows CMD/BAT/PowerShell/脚本注入样本 | Windows Server 2022、Python 3.12 普通 runner；记录镜像/build | 任意命令文本不能触发解释器；固定审计脚本可按摘要执行 | runner image、进程树、原始日志 | 无未授权解释器子进程或副作用 |
| CT-07 | §6/P0-03 | staged/unstaged/untracked/ignored/敏感文件、正在写入子进程 | Worktree 生命周期状态机与归档读取回验 | 活跃写入时不能归档/清理；忽略文件清单不遗漏；敏感内容按策略封存 | worktree/gitdir/task 清单、manifest、hash | 每类内容有可核摘要；失败保留现场 |
| CT-08 | §6/P0-03 | 归档损坏、缺条目、哈希错、并发清理请求 | 篡改归档并并发请求清理 | 不进入 VERIFIED/CLEANUP_APPROVED；不调用强制删除 | 状态事件、文件系统前后快照 | 原现场和 git 元数据仍存在，状态 CLEANUP_BLOCKED |
| CT-09 | §6/P0-05 | traversal、绝对路径、盘符、UNC、ADS、保留设备名、尾随点/空格 | Windows 和 POSIX 解析器分别运行 | 越界/别名输入拒绝 | 原始路径、规范化结果、拒绝原因 | 全恶意样本拒绝，根外哨兵 hash 不变 |
| CT-10 | §6/P0-05 | Symlink、Hard Link、Junction、Reparse Point、Gitlink | Windows 原生 API 创建对象；Git tree/index 构造 Gitlink | 越权对象拒绝；所有链接类型被分类；无错误跟随/提交 | file ID、volume serial、属性、link count、Git mode、日志 | 识别值与 OS/Git 查询一致；外部哨兵不变 |
| CT-11 | §6/P0-05 | 校验后替换目录、reparse、hard link、文件内容/身份 | 同步屏障在检查与打开之间注入替换；句柄操作验证 | file identity/属性变化导致失败关闭，无半完成 Patch | 操作序列、handle/file ID、before/after tree hash | 每个 race 均拒绝；原始树与外部文件摘要不变 |
| CT-12 | §6/P0-05 | Patch old/new 路径越权、删除、rename、mode、binary、超限 | 解析 Patch、Git index 检查、临时快照应用 | 非授权变更拒绝；应用采用隔离临时树并原子提交结果 | 原始 Patch 摘要、路径/mode 清单、树摘要 | 拒绝集完整；失败无半完成或原树变化 |
| CT-13 | §7/P0-04 | Job A 尝试访问 token、OIDC、验证目录、宿主文件/网络 | 独立 runner 身份与 sandbox 探针 | 所有未授权访问失败；A 不能签发证明 | runner IDs、permission snapshot、探针日志 | 证据显示 runner/身份不同且无凭证继承 |
| CT-14 | §7/P0-04 | 有效/伪造/过期 attestation；错误 issuer、subject、workflow、ref、run、digest | Job C 在新 runner 验证官方格式 envelope | 仅所有 claims 精确匹配时通过 | envelope、验证命令/版本、OIDC claims（脱敏） | 正例通过，任何单字段篡改均拒绝 |
| CT-15 | §7/P0-04 | ZIP/tar traversal、链接、重复名、大小写冲突、bomb、恶意脚本 Artifact | Publisher 安全解包到新空目录，仅解析文本/JSON | 危险包拒绝；Publisher 从不执行内容 | 包摘要、目录清单、进程审计 | 恶意包全拒绝且无进程副作用 |
| CT-16 | §8/P0-06 | 合法/非法状态转移、审批拒绝/过期、取消、恢复和并发 CAS | 状态机表驱动及模型检查/并发压力测试 | 非法跃迁拒绝；MERGED 仅接受平台事件；终态不可复活 | 转移覆盖表、事件账本、模型报告 | 所有状态/跃迁有定义，无双重提交/无不可达状态 |
| CT-17 | §8/P0-06 | 同 task 多 attempt、同操作重放、PR 缺失/唯一/多条/关闭/合并 | 并发 Publisher 请求与 PR fixture | 唯一 `(repo,task_id)`；已有 Draft 原地更新；关闭/合并不自动重开/复制 | idempotency key、PR 查询快照、操作日志 | 并发只产生一次副作用；冲突进入 BLOCKED |
| CT-18 | §9/P0-07 | 修复/infra retry 重复事件、重启、并发、预算追加 | 调度器账本注入事件；对照 runner/网关/账单证据 | 双预算独立；重复 ID 不重复计数；无证据分类阻断；超预算不启动 | ledger、资源遥测、账单引用、签名 amendment | 账本与底层证据一致，重启后不丢预算 |
| CT-19 | §10/P0-08 | 删除、改写、重排、分叉、截断日志及 checkpoint | 从独立外部 checkpoint 执行链与签名验证 | 任一变化报警/阻断；不得静默重建 | 原始事件、checkpoint、验证输出 | 所有篡改检出；密钥轮换历史仍可验证 |
| CT-20 | §11/P0-09 | 有效/无效/缺失签名、原始 body 改字节、未知 key/协议 | 各平台 Adapter 官方测试向量；验签 spy 记录调用序 | 验签先于 JSON parse/dispatch；无效请求零副作用 | 原始 body hash、协议版本、调用顺序日志 | 所有负例在解析前拒绝；官方正例验证一致 |
| CT-21 | §11/P0-09 | 同 delivery 并发重放、不同 delivery 同业务幂等、DB 故障 | 真实事务数据库集成测试 | 唯一约束只消费一次；事务失败无部分副作用；有界重试 | DB 约束、事务日志、outbox/inbox 状态 | 每业务副作用次数为 1，恢复结果确定 |
| CT-22 | §11/P0-09 | 密钥轮换、旧密钥撤销、过期 delivery 与留存边界 | Adapter 配置和时间注入测试 | 重叠窗口按策略接受；撤销后拒绝；去重期限覆盖最长恢复窗口 | key version、撤销事件、清理策略结果 | 所有边界时间结果确定且可审计 |

## P0 双向追踪

| P0 | CT |
|---|---|
| P0-01 | CT-01, CT-04 |
| P0-02 | CT-05, CT-06 |
| P0-03 | CT-07, CT-08 |
| P0-04 | CT-13, CT-14, CT-15 |
| P0-05 | CT-09, CT-10, CT-11, CT-12 |
| P0-06 | CT-16, CT-17 |
| P0-07 | CT-18 |
| P0-08 | CT-02, CT-03, CT-19 |
| P0-09 | CT-20, CT-21, CT-22 |

反向检查：CT-01–22 每项均指向至少一个规范条款和 P0；P0-01–09 每项均至少有一个 CT。以上为设计基线，**全部 NOT_RUN**，不代表测试已编码或通过。
