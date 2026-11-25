# 界面文案、切换动效与议论文样例修订

本记录保留 112 条公共样例先行更新时的验收与回滚证据。当时服务未重启，界面文案和动效尚未上线；后续统一纳入 0.1.8，最终代码与部署状态见 `docs/RELEASE_0.1.8.md`。

## 改动范围

- 精简学生端高频说明、空状态和错误提示，保留上传、费用、隐私、覆盖和删除提醒；不改模型系统指令。
- 复用项目 Open Design 的 Claude 设计约束：模块切换采用透明度过渡，进入 200ms、退出 140ms；小面板最多 6px 位移，减少动态效果时去除位移。快速连续导航跳过路由过渡，不以 fullPath key 强制重挂载视图。
- 独立议论文覆盖层修改 32 条语段、25 条句式、55 条词语好例与说明，共 112 条。原始提取文件、真实范文、记叙文和用户数据不修改。语段明确标为平台原创教学示例，原始词语反例保留。

## 验证证据

- `pnpm build`：退出 0，含 vue-tsc；日志 `/tmp/opencode/hs-study-copy-motion-build-final.log`。仍有既有 Mermaid 等大分包提示。
- 跨模块动效浏览器检查：10/10，退出 0；日志 `/tmp/opencode/hs-study-copy-motion-browser-final.log`。覆盖主模块、全屏教练、作文二级、快速导航、聊天草稿、侧栏、移动面板、减少动态效果、首屏和返回滚动。
- 作文导航回归：15/15，退出 0；日志 `/tmp/opencode/hs-study-copy-composition-browser-final.log`。
- 实际修订语料在独立 SQLite 临时库验证：基线 424 条，预演更新 112 条且全部回滚；实际更新 112 条、保留其余 312 条；再次导入新增 0、更新 0。记录 ID 和其他业务字段保持，version 按既有乐观锁递增。日志 `/tmp/opencode/hs-study-editorial-actual-final.log`。
- 内容结构复核：32/25/55 条，键与顺序稳定；语段正文 150–280 汉字、主题 2–4 个，原始八份资料与 HEAD 字节一致。独立复核指出的表达、引文搭配和标签问题已修正；最终覆盖文件 SHA256 为 `aa26cab3f2681661acd5059c03b00150197a8df07c3cb974d9e5c7aceadac90e`。
- 生产前定向测试：40 项通过，退出 0；日志 `/tmp/opencode/hs-editorial-production-local-tests.log`。

浏览器检查使用隔离 mock，不代表真实付费上游验收；未进行生产账户写入。临时检查服务已释放。

## 正式导入边界

导入前需另行确认目标数据库、备份与恢复方式，并先导出受管来源键对应记录核对。覆盖层按原始来源键更新公共示例正文，不删除重插。已有后台人工修改过的这 112 条正文会被覆盖，不能以测试结果推断生产库无冲突。

通用 `python -m app.seeds --subject chinese` 还会处理其他语文种子，生产执行前必须核对全部预演计数，不应直接照抄临时库命令。其 `--dry-run` 回滚数据写入，但入口仍会调用 create_all，不能声称完全只读。本次实际使用下述受控脚本，未运行通用种子导入。

### 受控导入脚本

`scripts/import_argumentative_overlay.py` 只读取 `passages/frames/lexicon` 中固定 revision 的 112 条，不运行其他种子。先指向目标库并确认表已存在；`--dry-run` 在回滚事务中输出逐条旧/新 stem 摘要与 planned create/update/skip，且不调用 `create_all`。

```bash
# 预演（必须显式指定 --dry-run）
python scripts/import_argumentative_overlay.py \
  --data-dir data/seeds/chinese/wenshu --dry-run

# 实际更新（必须显式 --apply；非交互环境还必须带确认 token）
python scripts/import_argumentative_overlay.py \
  --data-dir data/seeds/chinese/wenshu \
  --apply --confirm-revision argumentative-2026-11-25
```

脚本只按受管 `source_key` 更新这 112 条的 `stem`，保留记录 ID 与其他业务字段；`version` 由既有乐观锁自动递增。第二次执行应为 `created=0 / updated=0 / skipped=112`。后台人工修改过的这 112 条正文会被覆盖，执行前仍需备份并核对目标库。

## 2026-11-25 生产数据更新结果

- 用户确认“请更新”后执行，范围仅公共语段 32、句式 25、词语例句 55。生产库有 609 条 `wenshu:` 公共记录，比临时库多 185 条理解性默写；首次前置检查因数量差异停止，在查明原因后按 609 条基线重新核验，未扩大更新范围。
- 在线服务保持 `0.1.7-20261125-163341`，PID `206629` 全程不变。新脚本与种子解析器位于独立维护目录 `/opt/hs-study/maintenance/argumentative-20261125`，其余 app 模块只读复用生产版本，未覆盖活动 release。
- 备份目录：`/var/backups/hs-study/argumentative-20261125-141038`（目录名为 UTC 时间）。完整 PostgreSQL custom dump 为 98,259,254 字节，目录可读、393 行，所有备份和日志 SHA256 校验通过；未执行整库恢复测试。另有 609 条公共记录完整快照与 112 条目标快照，权限受限。
- PostgreSQL 预演：新增 0、更新 112、跳过 0；预演后公共记录与备份完全一致，证实回滚生效。
- 正式导入：新增 0、更新 112、跳过 0。逐条读回 `stem` 等于修订层，ID、答案、难度、审核状态、创建者和其他受保护字段保持不变；`version` 正常加 1，`updated_at` 按现有机制更新。
- 非目标 497 条公共记录完整字段前后相等，包括新增基线里的 185 条默写；本次不操作个人素材、练习、习作和会话表。
- 通过生产 `app.services.wenshu.load_library` 读取三集合，112 条 payload 全部一致；库 revision 为 `8ffb4b184bc64cfb7be00c5161247b51563b718c9ab9977da3ed6fb2d99fe164`。
- 更新后再次受控 dry-run：新增 0、更新 0、跳过 112；再次确认公共记录摘要未变。服务 healthz 正常，active/running。
- 生产日志位于备份目录：`before-check.log`、`import-dry-run.log`、`import-apply.log`、`verify.log`、`import-after-dry-run.log`；全量证据见 `SHA256SUMS`。
- 定点回滚脚本为备份目录下 `rollback-stems.sh`：仅语法检查通过，未执行。需要时在后端主机运行 `sudo bash /var/backups/hs-study/argumentative-20261125-141038/rollback-stems.sh --confirm-restore`；回滚前会检查正文与版本是否出现后续修改，出现漂移则拒绝覆盖，恢复正文时保留乐观锁版本递增。

客户端书库缓存有效期为 30 分钟，已打开页面另有内存态；旧页面可能暂时显示原内容。缓存过期后刷新页面可重新获取，退出再登录也会清理账号缓存。本次未强制清除用户浏览器数据或发布新前端。
