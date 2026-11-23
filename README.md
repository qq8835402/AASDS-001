# AASDS-001

AI 多智能体自动化软件研发规范与参考实现工程。当前交付为 **AASDS-001 V1.2.1 规范修订候选稿**，尚待独立审计、原始来源差异核对和人工冻结批准；不代表软件控制已实现、标准认证或生产就绪。

## 核心文档

- `docs/standard/AASDS-001-V1.2.1.md`：规范候选稿。
- `docs/standard/P0-TRACEABILITY.md`：P0 与测试双向矩阵、独立 P1 清单。
- `docs/standard/ENGINEERING-DECISIONS.md`：工程决策和未决边界。
- `docs/standard/CONFORMANCE-TESTS.md`：22 项客观符合性测试基线（全部尚未实现/运行）。
- `docs/standard/STANDARDS-MAPPING.md`：标准和官方技术来源参考映射。
- `docs/standard/SOURCE-REGISTER.md`：输入来源及缺失状态。

## 目录

- `docs/standard/`：规范、追踪、决策、测试和来源。
- `docs/audit/`：独立审计记录（明确区分审计记录与原始来源）。
- `docs/roadmap/`：后续工程工作清单。

## 建设阶段

- Phase 0：本地工程基线与规范来源登记。
- Phase 1：规范候选稿、P0 精度修订和独立审计。
- 后续阶段：经批准后实现 Schema、Policy、Worktree Manager、Patch Guard、Webhook/审计验证器和隔离 CI。

本阶段禁止将符合性测试基线描述为通过测试，也不启用无人值守生产工作流。
