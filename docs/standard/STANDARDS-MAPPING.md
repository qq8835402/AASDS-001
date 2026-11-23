# 国际标准与技术来源映射

**状态：参考映射，不是符合性声明或认证。** 本表版本和链接以本次修订时可指向的官方发布为依据；标注待核实的项目在冻结审查前须由审计者重新读取官方原文并固化快照/发布日期。

| 来源/版本 | 精确条款 | 映射内容 | AASDS 条款/证据 | 不适用及边界 | 状态 |
|---|---|---|---|---|---|
| RFC 8785 (June 2020) | §§3–4; Appendix B | JSON 输入约束、JCS 规范化与测试向量 | §3/§10 合同及事件摘要；CT-02 | 不定义合同 schema、密钥信任或授权 | 官方 RFC 链接已定位；独立逐条核对待审 |
| RFC 2104 (February 1997) | §§2–4 | 仅在平台采用 HMAC 时作为 MAC 构造背景 | §11 Adapter 条件性参考 | 不取代 GitHub/其他平台自己的 webhook 协议，不定义重放策略 | RFC 固定版本；平台适用性须逐 Adapter 核实 |
| NIST SP 800-218, SSDF v1.1 (February 2022) | PO.3、PO.5、PS.1、PW.4、PW.7、RV.1（映射候选） | 组织角色、保护软件、审查/测试安全性 | §5–10；CT-05–19 | 非逐条合规评估；未覆盖控制不得推断符合 | 控制编号与出版版本待独立核对 |
| NIST SP 800-204D (September 2024) | CI/CD pipeline security practices（具体小节待核实） | 安全 CI/CD、来源和制品保护 | §7、§10；CT-13–19 | 不等同特定平台部署配置 | 版本日期可识别；具体条款待核实 |
| SLSA Build Track v1.0 (April 2023) | Provenance requirements / levels（具体条款待核实） | 构建来源、构建者与材料/产物关系 | §7 attestation；CT-14 | AASDS 不宣称达到任何 SLSA level；需按适用版本逐项验证 | 固定为 v1.0 映射；后续版本须另立记录 |
| in-toto Attestation Framework / Statement v1 | Statement 与 envelope 规范（官方版本/字段链接待核实） | 绑定主体 digest、材料与步骤陈述 | §7、§10；CT-14/19 | attestation 不自动证明语义安全或测试充分 | 待固定规范 URL 与版本快照 |
| OWASP ASVS 5.0.0 (2025) | V1、V4、V7、V8（适用性候选） | 身份、访问控制、日志和数据保护参考 | §7、§10、§11 | ASVS 是应用验证目录；不直接认证 Agent 工作流 | 版本/章节待复核官方发布 |
| GitHub Actions Security Hardening, rolling documentation | `Secure use reference`、`OIDC`、`Using third-party actions`（文档无稳定版本） | 最小 `permissions`、OIDC、固定 Action SHA、隔离 runner | §7；CT-13–15 | 产品行为可能变化；执行前必须记录审计日期和仓库设置证据 | 官方 rolling URL；当前技术细节待运行时核验 |
| GitHub Webhook validation, rolling documentation | `Validating webhook deliveries` | 平台原始 body 签名验证与 delivery 标识 | §11；CT-20–22 | 不把不同平台头名/算法/重放语义混用 | 官方 rolling URL；Adapter 配置时锁定日期 |

## 官方来源链接

- RFC 8785 (RFC Editor)：https://www.rfc-editor.org/rfc/rfc8785
- RFC 2104 (RFC Editor)：https://www.rfc-editor.org/rfc/rfc2104
- NIST SP 800-218：https://csrc.nist.gov/pubs/sp/800/218/final
- NIST SP 800-204D：https://csrc.nist.gov/pubs/sp/800/204/d/final
- SLSA v1.0：https://slsa.dev/spec/v1.0/
- in-toto：https://github.com/in-toto/attestation
- OWASP ASVS：https://owasp.org/www-project-application-security-verification-standard/
- GitHub Actions security hardening：https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions
- GitHub webhook validation：https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries

正式冻结前须核实候选条款编号、发布日期及官方链接内容；无法核实的行不得升级为 VERIFIED。映射不是认证、审计结论或对供应商控制的证明。
