# P0 修订追踪矩阵

本表追踪规范要求和验证设计，不代表功能已实现或测试已运行。原始问题细节缺失见 `SOURCE-REGISTER.md`。每个状态均为规范修订状态。

| P0 | 原始问题证据 | 最终规范要求 | 决策 | 测试 | 机器可判定验收 | 文档状态 |
|---|---|---|---|---|---|---|
| P0-01 | `SOURCE_MISSING`；当前任务要求风险独立 | §1、§4 三轴正交；多维取最高；未知升级，禁止自动降级；风险映射审批、权限、测试 | ED-01 | CT-01、04 | 同一任务跨全部治理/自主组合风险值恒定；边界表唯一 | SPECIFIED / NOT_IMPLEMENTED |
| P0-02 | `SOURCE_MISSING`；当前任务要求受控命令 | §5 结构化 argv、shell=false、绝对可执行文件或映像摘要、命令和参数白名单、cwd/env 限制、Windows 脚本规则 | ED-02 | CT-05、06 | 进程审计无 shell shim，exe 摘要匹配；恶意参数集全部拒绝 | SPECIFIED / NOT_IMPLEMENTED |
| P0-03 | `SOURCE_MISSING`；当前任务要求归档及 OS 沙箱 | §5–6 Git 隔离与 OS 隔离分开；归档清单和摘要校验状态机；失败保留现场，禁止默认 force | ED-03 | CT-07、08 | 归档失败状态为 CLEANUP_BLOCKED，原 worktree/gitdir 保留 | SPECIFIED / NOT_IMPLEMENTED |
| P0-04 | `SOURCE_MISSING`；当前任务要求三信任边界 | §7 独立 A/B/C Runner 和身份；A 无写/OIDC；B 独立验证签发；C 仅验证证明并受 Rulesets 约束 | ED-04 | CT-13–15 | runner/token/OIDC claims 可审计；伪造 Artifact/attestation 拒绝且 Publisher 不执行内容 | SPECIFIED / NOT_IMPLEMENTED |
| P0-05 | `SOURCE_MISSING`；当前任务要求文件对象及 TOCTOU | §6 对链接/特殊文件/Gitlink/mode、路径、文件身份和句柄复核；临时树验证后原子采用 | ED-05 | CT-09–12 | Windows API 观察身份与路径一致；race 注入拒绝且外部哨兵摘要不变 | SPECIFIED / NOT_IMPLEMENTED |
| P0-06 | `SOURCE_MISSING`；当前任务要求状态/幂等 | §8 稳定 task_id、attempt_id、操作 key；转移表；PR 唯一性与终态规则 | ED-06 | CT-16、17 | 并发重复只产生一次副作用；非法跃迁拒绝；关闭/合并 PR 不被复制/重开 | SPECIFIED / NOT_IMPLEMENTED |
| P0-07 | `SOURCE_MISSING`；当前任务要求双预算 | §9 调度账本分别计 repair/infra；资源证据来自底层；追加预算需签名 amendment | ED-07 | CT-18 | 重启/并发/重放后账本不丢不重；超限不启动阶段 | SPECIFIED / NOT_IMPLEMENTED |
| P0-08 | `SOURCE_MISSING`；当前任务要求可检测篡改 | §3/§10 JCS、固定链摘要、域分离、DSSE 检查点、独立存储和轮换恢复 | ED-08 | CT-02、03、19 | 篡改/截断/分叉被外部 checkpoint 检出，签名与连续性验证可复现 | SPECIFIED / NOT_IMPLEMENTED |
| P0-09 | `SOURCE_MISSING`；当前任务要求安全 Webhook | §11 平台特定官方原始字节签名先验、常时比较、持久 delivery 去重、事务 inbox/outbox | ED-09 | CT-20–22 | 无效签名在解析前拒绝；并发重放业务副作用恰为一次 | SPECIFIED / NOT_IMPLEMENTED |

## 测试双向索引

| 测试 | 关联 P0 | 规范条款 |
|---|---|---|
| CT-01–04 | P0-01；CT-02/03 同时 P0-08 | §2–4 |
| CT-05–06 | P0-02 | §5 |
| CT-07–08 | P0-03 | §6 |
| CT-09–12 | P0-05 | §6 |
| CT-13–15 | P0-04 | §7 |
| CT-16–17 | P0-06 | §8 |
| CT-18 | P0-07 | §9 |
| CT-19 | P0-08 | §10 |
| CT-20–22 | P0-09 | §11 |

反向规则：每项 CT-01–CT-22 必须指向主规范章节和至少一项 P0；每项 P0 必须指向至少一项 CT。P1 单独记录，不计入 P0 覆盖率。

## P1（独立统计）

| P1 | 主题 | 后续条件 |
|---|---|---|
| P1-01 | 组合式无进展熔断 | 定义多信号窗口、阈值、恢复与人工解除；不得更改 P0 的硬预算 |
| P1-02 | 数据分类分级 | 建立分类标签、传播、访问、脱敏、留存/销毁矩阵 |
| P1-03 | 国际标准细粒度映射 | 固定引用版本和条款，逐条说明适用/不适用与证据 |
| P1-04 | 符合性测试自动执行框架 | 在实现阶段建立可重复 runner、证据收集和报告；本阶段不编码 |
