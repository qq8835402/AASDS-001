# 工程决策记录

状态：规范决策记录；不证明工程实现。Decision IDs 与主规范章节及 P0 矩阵对应。

| ID | 决策 | 理由/风险控制 | 验收引用 | 未决/实施边界 |
|---|---|---|---|---|
| ED-01 / P0-01 | Governance Profile、Autonomy Profile、Risk Level 三轴独立；每维评估后取最高风险；不确定升级；自动不得降级 | 防止组织规模或自动化程度稀释任务风险 | §4，CT-04 | Governance/Autonomy 各自完整枚举属于组织 Policy；不改变 R0–R3 算法 |
| ED-02 / P0-02 | 命令 ID 映射固定绝对 executable/映像 digest 和参数 schema；结构化 argv；shell=false；清洁 env/cwd；拒绝隐式脚本 Shell | argv 本身不限制危险二进制或危险参数 | §5，CT-05/06 | 可执行 allowlist 与版本清单是受保护运行配置，第二阶段实现 |
| ED-03 / P0-03 | Worktree 生命周期先冻结、归档、独立校验、授权，再精确非强制清理；任何异常保留现场 | Git 元数据和未跟踪/ignored 文件可能不在提交中 | §6，CT-07/08 | 归档产品、加密/保留后端及进程句柄探测需实现选型 |
| ED-04 / P0-04 | A 不可信执行无写/OIDC 凭证；B 新 Runner 独立验证和签发证明；C 新 Runner 仅验证并发布，绝不执行 Artifact | Job 拆分不足以证明权限隔离；contents:write 不能限定分支 | §7，CT-13–15 | OIDC claims、attestation 服务、Rulesets 需部署验证；缺失即 BLOCKED |
| ED-05 / P0-05 | 拒绝危险链接/特殊对象；路径字符串仅辅助；使用句柄/file identity；隔离临时树应用与回滚 | path-check/open 之间存在竞态与别名风险 | §6，CT-09–12 | Windows API 封装及文件系统支持矩阵须由目标 OS 验证 |
| ED-06 / P0-06 | task_id 稳定，attempt_id 每次执行唯一，idempotency key 标识具体副作用；状态持久 CAS；PR 按 repo+task 唯一 | 把任务身份与执行/操作重试区分，解决重复创建与并发跃迁 | §8，CT-16/17 | 状态存储和 GitHub API 原子性不完整时使用 outbox/恢复对账 |
| ED-07 / P0-07 | 调度控制面持久维护修复和 infra 两类独立预算，资源消耗取网关/Runner/OS/账单证据 | Agent 自报不能作为限制自身预算的权威 | §9，CT-18 | 账单延迟及估算偏差需设预留额度/超限熔断 |
| ED-08 / P0-08 | JCS 事件、域分离哈希链、detached DSSE 签名 checkpoint、独立 KMS 和外部保留锁存储 | 哈希链单独无法抵御控制所有存储的管理员 | §3/10，CT-02/03/19 | KMS/HSM 算法、轮换/恢复演练及法律保留期限需部署策略确定 |
| ED-09 / P0-09 | 按平台官方协议验原始字节签名后再解析；数据库唯一约束 + 事务 inbox/outbox 去重 | 时间戳或内存 cache 不能单独防重放/并发重复 | §11，CT-20–22 | 每个 Webhook Adapter 必须锁定官方协议版本、密钥轮换与去重保留天数 |

## 跨文件一致性规则

- 四类契约精确命名为 Task Contract、Interface Contract、Artifact Contract、Policy Contract；权威源见主规范 §2。
- 风险/治理/自主三轴定义以主规范 §1、§4 为准；P0 矩阵不得重新解释。
- Worktree 状态及清理安全规则以 §6 为准；`--force` 不得成为默认或自动恢复路径。
- 合法任务状态及 PR 语义以 §8 为准；测试与追踪文件只引用该状态集合。
- Job A/B/C 权限以 §7 为准；Publisher 没有执行 Executor 内容的权限。
- CT 测试设计不代表实现或通过；所有 CT 当前 NOT_RUN。
- 国际标准映射见 `STANDARDS-MAPPING.md`，引用待官方来源复核时必须标明。

## 来源与独立审计

完整 V1.2、顾问团三轮原件及前序 GPT 完整报告在当前工作区不可访问，状态 `SOURCE_MISSING`。本次依据用户明确列出的 P0 要求与独立审计意见补充工程决策；审计记录文件是新建记录，不冒充原始报告。规范修订仍需第二轮独立异构审计和原件差异核对。
