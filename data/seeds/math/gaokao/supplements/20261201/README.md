# Math gaokao supplements · 20261201 function figures

本轮只做**函数图像专题**：把题干能确定解析式、且原图引用仍为 `pending` 的题目，按
`src/lib/math-lab.ts` 的 `buildPlotSvg`（与前端函数画板同一条采样/渲染实现）重绘为
SVG，挂到对应题目上。

## 结果

| 项 | 值 |
|---|---|
| 基础数据 | `../20261128/questions_20261128_editorial.jsonl` |
| 输出 | `questions_20261201_function_figures.jsonl`（869 条，revision `20261201`） |
| 输出 SHA-256 | 见 `manifest_20261201_function_figures.json` / `SHA256SUMS` |
| 修改题目 | 9 条 |
| `verification_status` | 869 条全部仍为 `pending` |
| 图片引用 | 238 条：ready 11 / pending 223 / missing 4（唯一路径 210） |

## 9 张图的分工

**3 道“给图选解析式”替换题干 pending 图**（生成图为正确选项的解析式图像，已核对答案）：

- `gaokao-math:2023:tianjin:q04` → `f(x)=5cos x/(x²+1)`，答案 D
- `gaokao-math:2025:tianjin:q03` → `f(x)=|x|/(x²−1)`，答案 D
- `gaokao-math:2026:tianjin:q04` → `f(x)=−x+sin πx`，答案 C

这三条替换后 `figure_pending` 已清除，`needs_review` 置 false；仍因难度仅
`estimated`、评分规则未知而保持 `pending`。

**5 道“选图象”只补解析参考图**（四个选项图缺原件，不能凭空造 A/B/C/D）：

- `2022 national-a-li q07` / `2022 national-a-sci q05`：`(3^x−3^(−x))cos x`
- `2022 tianjin q03`：`|x²−1|/x`
- `2024 national-a-li q08` / `2024 national-a-sci q07`：`−x²+(e^x−e^(−x))sin x`

**1 道双曲线交点题替换解析图**：

- `2024 new-1 q07`：`y=sin x` 与 `y=2sin(3x−π/6)` 在 `[0,2π]` 上的 6 个交点，答案 C；
  替换原 `pending` 的 `/math/figures/2024/new-1/q07_solution.png`。

## 为什么没有“全绿”

- 869 条难度全部是 `estimated`（题位启发式，非官方），合同要求 `provided` 才能 verified。
- 869 条评分策略全部 `rule_known=false` / `max_score=null`。
- 另有 186 条保留真实 warning（重复选项等），不能 verified。
- 剩余 149 条仍带 pending/missing 图：103 条题干或选项待补，46 条仅解析图待补。主体是立体几何、
  三视图、统计直方图、圆锥曲线，不是 `y=f(x)`，函数画板画不出来；选项为图片的题还缺原图，
  无法复原 A/B/C/D。

因此本轮不修改任何 `verification_status`，也不伪造 `provided` 难度或分值。

## 复现

```bash
cd <repo-root>
node scripts/math_figures/render.mjs
backend/.venv/bin/python data/seeds/math/gaokao/supplements/20261201/build_function_figures.py
```

`render.mjs` 用 `tsc` 编译 `scripts/math_figures/entry.ts`，直接调用 `buildPlotSvg`，
逐张写出 SVG 并在 `rendered.json` 记录 sha256；构建脚本校验文件哈希、替换/追加图引用、
重新走 `GaokaoQuestionRecord` 校验并重算 `content_hash`。

导入 dry-run（不会写库）：

```bash
backend/.venv/bin/python scripts/import_math_gaokao.py \
  --input data/seeds/math/gaokao/supplements/20261201/questions_20261201_function_figures.jsonl \
  --dry-run --report /tmp/opencode/import-20261201-dryrun.json
```

正式 apply / 部署静态资源仍需单独授权。

## 生产应用记录（2026-12-01）

- 提交 `6723a7de1638bd13f30fc6a91adb763c6d27a3e2` 已推送到 `main`；同 SHA CI run
  `46677549203` 成功。
- 生产库备份：`/var/backups/hs-study/math-20261201-233200-preapply.dump`
  （101 MB，`pg_restore -l` 470 条），备份后执行导入。
- 生产 dry-run：`planned_update=869 / conflict=0`；apply：`updated=869 / created=0 /
  skipped=0`；重放：`skipped=869`。869 行 revision 全部为 `20261201`，version 各 +1，
  只有 9 行 content_hash 变化。
- 9 张 SVG 已同步到当前活动前端目录
  `/www/study/prepared/0.2.1-20261130-145507/dist/math/figures/editorial/`；逐一通过
  `https://study.xiaobocloud.fun` 访问，均 HTTP 200 且响应 SHA-256 与本地文件一致。
- 生产图状态与候选清单一致：ready 11 / pending 223 / missing 4（唯一路径 210）；
  `verification_status` 仍全部为 `pending`。
- 本轮没有触发 0.2.1 应用 deploy：当前 main 还包含未发布的 0.2.1 后端改动和
  Alembic `a4d8e2c7f901 → f3a9c1d7e5b2` 迁移，超出“补图上线”的授权范围。静态图与
  数据已生效；完整 0.2.1 发布需单独授权后走 `deploy.yml`。

回滚：数据库用上述 dump 恢复；前端删除这 9 个新增 SVG 即可，下一次整包部署会以
仓库构建结果覆盖活动 dist。
