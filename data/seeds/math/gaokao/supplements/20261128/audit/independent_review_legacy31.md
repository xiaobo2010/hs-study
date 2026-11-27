# 高考数学 20261128 delta：独立数学与来源核验

核验人：Explorer（只读）。范围：仅 31 条记录补丁的数学正确性 + 数据来源/字段边界。
未改 repo、未写生产、未跑全量测试、未联网、未调用付费 AI。

## 0. 快照（本报告只对以下哈希负责）

| 项 | 值 |
|---|---|
| delta | `/tmp/opencode/hs-math-supplement-20261127/proposed_delta_20261128.jsonl` |
| delta sha256 | `6402174bfb2bac2e82f91555fc904e5e7b77222e3392d1eef4370d3cb07d0a27` |
| delta 大小/行数 | 87825 bytes / 31 行 |
| delta mtime | 2026-11-27 23:00:07 +0800 |
| base | `/home/xiaobo2010/hs-study/data/seeds/math/gaokao/release/questions_20261123_release.jsonl` |
| base sha256 | `487544f598ce9ff3782883ae4566a35d2d62663b8cf8954e4a11e22a7ef7881e`（与 delta_validation.json 一致） |
| 生成器 | `build_batch.py`（22:59 版，已加 `legacy_row()` 剥离 `stem.difficulty_source`） |
| 校验器 | `validate_delta.py`（23:00 版，已加 legacy 键集检查） |

注意：核验期间该文件被作者改过 3 次（22:50/22:54/22:57/23:00）。此前两版的两个问题在**当前快照已修复**：
1. 22:50 版上海 q15 图被 worktree 的 `ready` PDF 裁图覆盖（已恢复 release 的 pending SVG）；
2. 22:57 版全部 31 行带 `stem.difficulty_source: null`，旧 schema 会整批 `extra_forbidden`（23:00 版已剥离）。
如果 parent 手上的 delta 哈希不是 `6402174b…`，请先重跑本报告第 6 节检查。

## 1. 结论

- **数学答案 31/31 正确**，无数学错误、无答案字母与选项不符。
- **无数学阻断项**。
- 建议入库前改文本的 4 条（答案均不改）：上海 q16、全国乙理 q10、全国乙理 q16、2025 北京 q15（归因措辞）。
- **可原样入库 27 条**。
- 批次级检查：字段边界 0 越界；图片 0 张 ready；31 条全部 `pending` / `difficulty=null`；legacy 键集与新契约均通过；`content_hash` 在新旧 schema 下均自洽。

## 2. 31 条逐条独立验算

“独立验算”不是比对答案字母，而是按存储题干/选项重算。存储题干与 release 逐字段一致（除允许字段），下表按 delta 当前文本核验。

| # | source_key | 答案 | 独立验算要点 | 判定 |
|---:|---|---|---|---|
| 1 | 2022 shanghai q01 | `2+2i` | 2(1+i)=2+2i | 原样批准 |
| 2 | 2022 shanghai q02 | 6 | a²=9, 2a=6 | 原样批准 |
| 3 | 2022 shanghai q03 | π | cos²−sin²+1=cos2x+1, T=π | 原样批准 |
| 4 | 2022 shanghai q04 | 3 | 2a−3=a | 原样批准 |
| 5 | 2022 shanghai q05 | 24π | 9π→r=3, 2πrh=24π | 原样批准 |
| 6 | 2022 shanghai q06 | 3/2 | 交点 (1/2,1/2)，两侧都更大 | 原样批准 |
| 7 | 2022 shanghai q07 | 10 | C(n,2)=45 | 原样批准 |
| 8 | 2022 shanghai q08 | 1 | a²=1 且 −a=−1；a=−1 不成立 | 原样批准 |
| 9 | 2022 shanghai q09 | 3/7 | (C3,1C4,2+C3,2C4,1)/C8,4=30/70 | 原样批准 |
| 10 | 2022 shanghai q10 | 98 | S_n=(d/2)n(n−5)，{-6,-4}+n=5..100 的 96 个 | 原样批准 |
| 11 | 2022 shanghai q11 | ⁴√5 | Gram det=λ²(λ⁴−5)；**共面前提来自题干“平面向量”** | 原样批准（见 3.1） |
| 12 | 2022 shanghai q13 | B | [−1,2)∩Z={−1,0,1} | 原样批准 |
| 13 | 2022 shanghai q14 | A | a≠b 时 a+b>2√ab 严格；C 在 a=4b 取等 | 原样批准 |
| 14 | 2022 shanghai q15 | D | 坐标系精确求交，Q 与两线段均无交点；P/B/R 均有内点交 | 原样批准（见 3.2） |
| 15 | 2022 shanghai q16 | B | ②任意直线有限点；①y=20.2 在 k=4 与 k=5 圆之间 | **改文本后批准**（竖直线未证，见 3.3） |
| 16 | 2023 b-li q01 | C | 2−1−2i=1−2i, |·|=√5 | 原样批准 |
| 17 | 2023 b-li q02 | A | U\N={2,4,8}，并 M 得 {0,2,4,6,8} | 原样批准 |
| 18 | 2023 b-li q04 | C | sin(A−B)=sinC；第二情形 B=0 舍；A=π/2, B=3π/10 | 原样批准 |
| 19 | 2023 b-li q05 | D | 化简得 cosh((a−1)x)=cosh x ⇒ a=0 或 2；a=0 无定义 | 原样批准（见 3.4） |
| 20 | 2023 b-li q06 | B | EC=(1,2), ED=(−1,2)，点积 3 | 原样批准 |
| 21 | 2023 b-li q07 | C | 扇环圆心角 π/2，概率 1/4 | 原样批准 |
| 22 | 2023 b-li q08 | B | 极小值<0 ⇒ t√(t/3)>3 ⇒ t>3；a=−3 仅二重根 | 原样批准 |
| 23 | 2023 b-li q09 | A | 1−1/6=5/6 | 原样批准 |
| 24 | 2023 b-li q10 | D | 相邻轴间距 T/2；f(π/6)=−1, f(2π/3)=1；φ=−5π/6；值 √3/2 | **补一句“相邻”论证**（见 3.5） |
| 25 | 2023 b-li q11 | C | 圆心 (2,1), r=3；max(x−y)=1+3√2 | 原样批准 |
| 26 | 2023 b-li q12 | D | k=9x0/y0；A/B 判别式<0，C 为渐近线，D 判别式>0 且中点 (−1,−4) | 原样批准 |
| 27 | 2023 b-li q13 | 9/4 | p=5/2，准线 x=−5/4 | 原样批准 |
| 28 | 2023 b-li q14 | −√10/5 | (1−3)/√10 | 原样批准 |
| 29 | 2023 b-li q15 | 8 | 三顶点代入 z=2x−y：8,−2,3 | 原样批准 |
| 30 | 2023 b-li q16 | 2 | R=2, r=√3, d=1；弦长/坐标法均得 2 | **补符号或改弦长法**（见 3.6） |
| 31 | 2025 beijing q15 | BC | A 矛盾、B 取 −x/3、C 取 ½cosx+mx、D 代入 x=0 | **改归因措辞后批准**（见 3.7） |

## 3. 重点项深入

### 3.1 上海 q11（Gram 行列式）
题干原文确认是“**平面**非零向量”。三个平面向量必线性相关，故 Gram 行列式为 0 的前提成立；若题干是“空间向量”，该前提不成立（例如 λ=2 时 det=44>0，答案不唯一）。
矩阵
`[[λ²,0,2],[0,λ²,1],[2,1,λ²]]` 的行列式 = λ²(λ⁴−1)−4λ² = **λ²(λ⁴−5)**。
λ>0 ⇒ λ⁴=5 ⇒ λ=⁴√5。存在性：λ⁴=5 时顺序主子式 λ²=√5、λ⁴=5、λ⁴−4=1、λ⁴−1=4 均正，Gram 半正定且秩 2，可在平面内实现。
结论：**答案与推导正确**。建议把首句改成“因 a,b,c 均为平面向量，三向量线性相关，故 Gram 行列式为 0”，把前提写死（可选，非阻断）。

### 3.2 上海 q15（“可视”）
按棱长 2 取坐标，精确解（分数）：
- D1P 与 A1S：t=1/2, s=1/2，交点 (1/2,1,1)，两参数均在 (0,1)；
- D1R 与 B1D：t=2/3, s=1/3，交点 (4/3,2/3,4/3)，均在 (0,1)；
- D1B 与 B1D：t=s=1/2，交点 (1,1,1)；
- D1Q 与 A1S：无解；D1Q 与 B1D：无解。
补充边界：A1S 与 B1D 本身交于 (2/3,4/3,2/3)，但 D1Q 不经过该点；四个候选线段均不与 A1S/B1D 共线或平行，无“竖直/投影退化”情形。故 Q 可视，选 D。
结论：**原样批准，无需改**。

### 3.3 上海 q16（② 漏竖直线；① 区间措辞）
② 的证明只写了直线 `y=mx+b`，**未覆盖竖直线 `x=c`**。竖直线条件为 `|c−k| ≤ 2√|k|`，即 `(k−c)² ≤ 4|k|`，对 k≥0 与 k<0 分别是有界二次不等式，仍只有有限个整数 k。结论“②不成立”正确，但证明不完整，必须补竖直线情形。
① 中“区间 `[k²−2√|k|, k²+2√|k|]` 当 |k|≥4 后两两分离”不严谨：k 与 −k 的纵向区间完全重合，并非“两两分离”。可不依赖“分离”，直接给界：
- |k|≤4 时上界最大为 k=4 的 16+4=20 < 20.2；
- |k|≥5 时下界最小为 25−2√5≈20.528 > 20.2。
故 y=20.2 不在任何圆上；k=4 圆在直线下方、k=5 圆在直线上方，①成立。
结论：答案 B 正确，**需改证明文本**（见第 5 节可直接替换的全文）。

### 3.4 全国乙理 q05（偶函数与分母）
独立化简：f(−x)=f(x)（x≠0）⇒ `e^x+e^{−x}=e^{(a−1)x}+e^{−(a−1)x}` ⇒ |a−1|=1 ⇒ a=0 或 2。
a=0 时 `e^{ax}−1≡0`，f 在 R 上无定义（不是“偶函数”），舍去；a=1、a=−1 数值验证均不偶；a=2 数值验证 f(−x)=f(x)。
结论：**原样批准**。可把“分母恒为零”改成“e^{ax}−1≡0，f 在 R 上无定义”，更准确（可选）。

### 3.5 全国乙理 q10（相邻对称轴前提）
解法直接写“间距 π/2 = T/2”，默认了两轴相邻。补证：若间距为 k·T/2（k≥2），则区间长度 π/2 = kT/2 ≥ T；正弦函数在长度 ≥T 的区间内必同时取到最大值与最小值，不可能单调递增，故 k=1，π/2=T/2。
数值复核 k=2,3,4（T=π/k）在 [π/6,2π/3] 上均非单调；k=1 时 φ=−5π/6，f(−5π/12)=sin(π/3)=√3/2。
结论：答案 D 正确，**补一句“两轴必相邻”即可**。

### 3.6 全国乙理 q16（O 在平面哪一侧）
原式 `OS²=AG²+(h−1)²` 隐含 O 与 S 在平面同侧；严格说需排除异侧（异侧代入得 h=0 或负值，舍去）。更干净的写法：O 到直线 SA 的距离等于 AG=√3，故弦长 `SA=2√(R²−AG²)=2√(4−3)=2`。
结论：答案 2 正确，**建议替换为弦长论证**（消除符号假设）。

### 3.7 2025 北京 q15（答案 BC 与归因）
独立验证：
- A：递增且 f(x)+f(2x)=−x。x>0 时 f(4x)≥f(x) ⇒ f(4x)+f(2x) ≥ f(x)+f(2x) ⇒ −2x ≥ −x ⇒ x≤0，矛盾；A 假。
- B：f=−x/3，f(x)+f(2x)=−x，递减；真。
- C：f=½cosx+mx，f(x)+f(−x)=cosx，m 任意；真。
- D：x=0 得 0=1；假。
故 BC 正确。归因问题：该答案来自**上游原解析末句“故答案为：BC”**及 `answer_mention="BC"`，不是本批自写；当前 scope_note 的 `[self-derived-answer-v1 …]` 标签会让人误以为是自写推导。**需改为“从上游解析抽取”**（见第 5 节）。

## 4. 字段、资产与归因核验

对 `6402174b…` 快照，与 release 逐路径 diff（含新增键检测）：

- 31 条允许变化仅：`explanation`、`answer`（仅北京 q15）、`stem.warnings`、`stem.source.scope_note`、`stem.source.revision`、`stem.source.content_hash`。
- **无新增键**：`stem.difficulty_source` 已不存在（22:57 版曾有，旧 schema 会 31/31 `extra_forbidden`；23:00 已修复）。
- 图片：31 条中仅上海 q15 有 1 张图，`status=pending`，path/sha/alt/source_ref **与 release 完全一致**；无 ready、无 missing、无 `explanation.figures`、无 `/2024/new-1/` 引用。
- 31 条全部 `verification_status=pending`、`difficulty=null`、`verification_approved=false`；`needs_review=true` 未被改动。
- `content_hash`：用 **HEAD（已部署）schema** 重算，31/31 与文件内哈希一致；也通过当前工作树 schema。
- 归因：30 条解析均有 `[self-derived-v1 2026-11-27; 非上游原解析，待数学复核]`，明确“非上游”；`raw_solution_latex=null`，没有伪造上游原文证据。唯一问题是北京 q15 的 `self-derived-answer` 标签（见 3.7）。
- `delta_validation.json`：`ok=true`、`legacy_keyset_ok=true`、`new_contract_ok=true`、`with_unexpected_changes=0`、`any_ready_figure=false`。该校验器现在能抓“新增键”，但**不校验数学，也不校验归因语义**，不能替代本报告。

## 5. 给原作者的精确修复（可直接粘贴）

修完任一条后必须重跑 `build_batch.py` → `validate_delta.py`；`solution_latex` 改动会改变 `content_hash`，属预期。**必须在 apply 20261128 之前改完**，否则同 revision 不同 hash 会触发 `target_drift`。

### 5.1 上海 q16（全文替换 solution）
```
对非竖直线 \(l:y=mx+b\)，与圆 \(C_k\) 有交点需 \(\frac{|mk-k^2+b|}{\sqrt{1+m^2}}\le2\sqrt{|k|}\)；当 \(|k|\) 充分大时左边为 \(k^2\) 量级、右边为 \(\sqrt{|k|}\) 量级，故满足该不等式的整数 \(k\) 只有有限个. 对竖直线 \(x=c\)，条件为 \(|c-k|\le2\sqrt{|k|}\)，即 \((k-c)^2\le4|k|\)，同样只有有限个整数 \(k\) 满足. 因此任一直线 \(l\) 上至多有有限个 \(\Omega\) 中的点，②不成立.
取水平直线 \(y=20.2\). 当 \(|k|\le4\) 时，区间 \([k^2-2\sqrt{|k|},k^2+2\sqrt{|k|}]\) 的上界不超过 \(16+4=20<20.2\)；当 \(|k|\ge5\) 时，下界不小于 \(25-2\sqrt5>20.2\). 故 \(20.2\) 不在任何圆上，\(l\) 上无 \(\Omega\) 的点；而 \(k=4\) 的圆在 \(l\) 下方、\(k=5\) 的圆在 \(l\) 上方，①成立. 故选 B.
```

### 5.2 全国乙理 q10（替换前两句）
```
两条对称轴间距为 \(\frac{2\pi}{3}-\frac\pi6=\frac\pi2\). 若该间距为 \(k\cdot\frac T2\)（整数 \(k\ge2\)），则区间长度 \(\frac\pi2\ge T\)，正弦函数在区间内必同时取到最大值与最小值，不可能单调递增，故 \(k=1\)，即 \(\frac\pi2=\frac T2\)，\(T=\pi\)，\(\omega=2\).
```
其后原文“区间上单调递增 … 选 D”保持不变。

### 5.3 全国乙理 q16（替换推理段）
```
设 \(\triangle ABC\) 的外心为 \(G\)，球心为 \(O\). 正三角形边长 3，外接圆半径 \(AG=\frac{3}{\sqrt3}=\sqrt3\)，故 \(O\) 到平面 \(ABC\) 的距离 \(OG=\sqrt{R^2-AG^2}=1\). 因 \(SA\perp\) 平面 \(ABC\)，\(O\) 到直线 \(SA\) 的距离等于 \(AG=\sqrt3\)，故弦长 \(SA=2\sqrt{R^2-AG^2}=2\sqrt{4-3}=2\).
```

### 5.4 2025 北京 q15（改常量 `ANSWER_PROVENANCE`）
```
[answer-extracted-from-upstream-solution 2026-11-27; 依据原解析末句“故答案为：BC”与 answer_mention，非本批自写]
```

### 5.5 可选
- 上海 q11 首句改为：“因 \(\mathbf a,\mathbf b,\mathbf c\) 均为平面向量，三向量线性相关，故 Gram 行列式为 0：…”
- 全国乙理 q05 把“a=0 使分母恒为零舍去”改为“a=0 时 \(\mathrm e^{ax}-1\equiv0\)，\(f(x)\) 在 \(\mathbb R\) 上无定义，舍去”。

## 6. 可执行检查（期望退出码 0）

```bash
# 6.1 快照
sha256sum /home/xiaobo2010/hs-study/data/seeds/math/gaokao/release/questions_20261123_release.jsonl
# 期望 487544f598ce9ff3782883ae4566a35d2d62663b8cf8954e4a11e22a7ef7881e
sha256sum /tmp/opencode/hs-math-supplement-20261127/proposed_delta_20261128.jsonl
# 期望 6402174bfb2bac2e82f91555fc904e5e7b77222e3392d1eef4370d3cb07d0a27

# 6.2 字段边界 + 新增键（0 越界）
python3 - <<'PY'
import json
base={json.loads(l)['source_key']:json.loads(l) for l in open('/home/xiaobo2010/hs-study/data/seeds/math/gaokao/release/questions_20261123_release.jsonl')}
d=[json.loads(l) for l in open('/tmp/opencode/hs-math-supplement-20261127/proposed_delta_20261128.jsonl')]
ALLOWED={'answer','explanation','explanation.text','explanation.solution_latex','explanation.raw_solution_latex','explanation.final_answer_mention','stem.warnings','stem.source.scope_note','stem.source.revision','stem.source.content_hash'}
def walk(p,a,b,o):
    if type(a)!=type(b): o.append((p,'TYPE')); return
    if isinstance(a,dict):
        for k in sorted(set(a)|set(b)):
            q=f'{p}.{k}' if p else k
            if k not in a: o.append((q,'ADDED'))
            elif k not in b: o.append((q,'REMOVED'))
            else: walk(q,a[k],b[k],o)
    elif isinstance(a,list):
        if len(a)!=len(b): o.append((p,'LEN')); return
        for i,(x,y) in enumerate(zip(a,b)): walk(f'{p}[{i}]',x,y,o)
    elif a!=b: o.append((p,'CHG'))
bad=[]
for r in d:
    o=[]; walk('',base[r['source_key']],r,o)
    bad += [(r['source_key'],x) for x in o if x[0] not in ALLOWED]
print('unexpected:',bad); assert not bad
print('pending:',all(r['verification_status']=='pending' and r['difficulty'] is None for r in d))
print('ready figs:',sum(1 for r in d for f in r['stem']['figures'] if f['status']=='ready'))
PY

# 6.3 旧（已部署）schema 兼容 + hash 自洽（31/31）
cd /home/xiaobo2010/hs-study && backend/.venv/bin/python - <<'PY'
import subprocess,json
src=subprocess.check_output(['git','show','HEAD:backend/app/schemas/math_bank.py'],text=True)
ns={'__name__':'h'}; exec(compile(src,'H','exec'),ns)
H=ns['GaokaoQuestionRecord']; H.model_rebuild(_types_namespace=ns)
n=ok=0
for l in open('/tmp/opencode/hs-math-supplement-20261127/proposed_delta_20261128.jsonl'):
    r=json.loads(l); n+=1
    rec=H.model_validate(json.loads(json.dumps(r))); out=rec.model_dump(mode='json')
    ok += out['stem']['source']['content_hash']==r['stem']['source']['content_hash']
print('HEAD valid/hash-ok:',ok,'/',n)
PY

# 6.4 作者校验器（会重写 delta_validation.json，只读审阅时可不跑）
python3 /tmp/opencode/hs-math-supplement-20261127/validate_delta.py; echo $?
# 期望 0；summary.ok=true, legacy_keyset_ok=true, any_ready_figure=false
```

数学抽查（本报告已实跑，全部 PASS）：
- 上海 q15：四个候选线段与 A1S/B1D 的分数坐标交点（见 3.2）；
- 上海 q16：竖直线 x=c 下 `|c−k|≤2√|k|` 对 |c|≤20 最多 19 个 k，有限；y=20.2 对 |k|≤2000 不落在任何圆区间；
- 全国乙理 q12：A、B 判别式为 −32/9、−20/9，C 为渐近线无交点，D 判别式 28/9>0 且中点 (−1,−4)；
- 全国乙理 q05：a=2 偶，a=0 全无定义，a=±1 不偶；
- 全国乙理 q10：k=2,3,4 在区间上均非单调，k=1 才可能。

## 7. 批准 / 有条件 / 阻断

**无数学错误、无数学阻断。** 分批如下：

- **可原样入库（27）**：
  `2022:shanghai:q01,q02,q03,q04,q05,q06,q07,q08,q09,q10,q11,q13,q14,q15`；
  `2023:national-b-li:q01,q02,q04,q05,q06,q07,q08,q09,q11,q12,q13,q14,q15`。
- **改文本后批准（3，答案不变）**：
  - `2022:shanghai:q16` — 补竖直线、改区间论证（5.1）；
  - `2023:national-b-li:q10` — 补“两轴相邻”（5.2）；
  - `2023:national-b-li:q16` — 改弦长法/补符号（5.3）。
- **改归因后批准（1，答案不变）**：
  - `2025:beijing:q15` — 把 `self-derived-answer` 改为 `answer-extracted-from-upstream-solution`（5.4）。
- **批次阻断**：当前快照无。若使用 22:57 之前的版本，则因 `stem.difficulty_source: null` 被旧 schema 整批拒绝，必须重新生成；当前 `6402174b…` 已无此问题。

给 parent 的最短执行路径：让作者按 5.1–5.4 改 `build_batch.py` 文本 → 重新生成 → 重跑 6.2/6.3/6.4 → 再 dry-run。5.5 为可选项，不影响批准。

---

# 附录 A：冻结版复核（2026-11-27 23:09 追加）

## A.1 认证对象（唯一有效快照）

| 项 | 值 |
|---|---|
| delta | `/tmp/opencode/hs-math-supplement-20261127/proposed_delta_20261128.jsonl` |
| delta sha256 | `3eb779bd9665e8103b7c3d362ff91407be057410125ef412c49fcf47a36278c0` |
| bytes / 行数 | 88644 / 31 |
| mtime | 2026-11-27 23:06:54 +0800 |
| base sha256 | `487544f598ce9ff3782883ae4566a35d2d62663b8cf8954e4a11e22a7ef7881e` |
| 生成器 | `build_batch.py` sha256 `02da08a669861b05282aedfe44b4a95c320c07d640ca879828d64c24db7c9bff` |
| 校验器 | `validate_delta.py` sha256 `f927d89477c53eb00a661976bdde80aeacd2c05e200625e86c21145a3e1b69e4` |

本附录只对上述 delta 哈希负责。若文件再变，认证自动失效，需重跑 A.5。

## A.2 与上一认证版（`6402174b…`）的差异：恰好 6 处，全部为要求的修正

对 30 条解析文本逐条做 SHA-256 比对，只有 5 条变化；北京 q15 解析未动，仅 scope_note 变化。

| 记录 | 修正 | solution sha256 前 12 位（旧→新） |
|---|---|---|
| `2022:shanghai:q11` | 补“平面向量 ⇒ 三向量线性相关”前提（§5.5a） | `be0b45b86435` → `2fa30873bf8e` |
| `2022:shanghai:q16` | 补竖直线 `x=c`；①改为有界论证（§5.1） | `8092ed128f32` → `2cb3c007d848` |
| `2023:national-b-li:q05` | a=0 明确“在 R 上无定义”（§5.5b） | `1ca5cd144fb4` → `4e3f3d8c7d88` |
| `2023:national-b-li:q10` | 补“两对称轴必相邻”论证（§5.2） | `7dd2a2c5d282` → `4fc21ada4eda` |
| `2023:national-b-li:q16` | 改弦长法，去掉同侧假设（§5.3） | `e94dbb7716f4` → `14c0ad345566` |
| `2025:beijing:q15` | scope_note 改为 `answer-extracted-from-upstream-solution`（§5.4） | 解析不变；answer/hash 不变 |

**其余 26 条解析文本逐字节未变**（solution SHA-256 与上一版清单一致）；**其余 25 条记录整体未动**。对全部 31 条另做字段不变量核验：`answer`、`stem`（除允许字段）、`stem.figures`、`stem.warnings`、`scope_note`、`revision`、`verification_status`、`difficulty` 均等于“release + 既定变换”，**未发现任何额外语义编辑**。北京 q15 的 `explanation.raw_solution_latex`/`final_answer_mention` 仍是上游原文（BC），符合预期，不是漂移。

## A.3 六处修正的独立数学/归因复核

1. **上海 q11**：`a,b,c` 为平面向量 ⇒ 线性相关 ⇒ Gram det=0 前提成立；det=λ²(λ⁴−5)，λ>0 ⇒ λ=⁴√5。PSD 顺序主子式 √5, 5, 1, 4 均正，可实现。正确。
2. **上海 q16**：② 非竖直线：左边 k² 量级、右边 √|k| 量级 ⇒ 有限个 k；竖直线 `|c−k|≤2√|k|` ⇔ `(k−c)²≤4|k|`，对 k≥0、k<0 均为有界二次不等式 ⇒ 有限个 k（例：c=7 时 k∈[4,14] 共 11 个；c=0 时 k∈[−4,4] 共 9 个）。①：|k|≤4 时上界≤16+4=20<20.2；|k|≥5 时下界≥25−2√5≈20.53>20.2；k=4 圆在直线下方、k=5 圆在上方。B 正确。
3. **全国乙理 q05**：a=0 时 `e^{ax}−1≡0`，f 在 R 上无定义；a=2 时 f(−x)=f(x) 数值验证成立；a=±1 不偶。D 正确。
4. **全国乙理 q10**：若两轴间距 k·T/2（k≥2），区间长 π/2=kT/2≥T，正弦在区间内必取到最大、最小值，不可能单调递增 ⇒ k=1，T=π；φ=−5π/6，f(−5π/12)=√3/2。D 正确。
5. **全国乙理 q16**：OG=√(4−3)=1；O 到直线 SA 的距离 = AG=√3；弦长 `2√(R²−AG²)=2`。答案 2 正确，且不再依赖 O、S 同侧。
6. **北京 q15**：BC 的独立真值验证不变（A 矛盾、B −x/3、C ½cosx+mx、D x=0 矛盾）；归因现在明确为“从上游解析末句抽取”，不再误标自写。

## A.4 机器边界与哈希

- HEAD（已部署）schema：31/31 校验通过，且 `stem.source.content_hash` 与重算值一致。
- `delta_validation.json`（23:06:55 重生成）：`ok=true`、`legacy_keyset_ok=true`、`new_contract_ok=true`、`with_unexpected_changes=0`、`with_new_keys=0`、`all_pending=true`、`all_difficulty_null=true`、`any_ready_figure=false`。
- 无 `stem.difficulty_source`；无新增键；31 条全 `pending`、`difficulty=null`。
- 图片：仅上海 q15 一张，`status=pending`，path/sha/alt/source_ref 与 release 完全一致；0 张 ready、无 explanation figures、无 `/2024/new-1/`。
- 变更后的 content_hash 示例：sh q11 `7f37e79e…`、sh q16 `f6fe037f…`、nb q05 `da69dfa8…`、nb q10 `5ecf8c91…`、nb q16 `6cf78b58…`；北京 q15 仍 `e05ba4db…`（scope_note 不入哈希）。

## A.5 复跑（期望退出码 0）

```bash
sha256sum /tmp/opencode/hs-math-supplement-20261127/proposed_delta_20261128.jsonl
# 期望 3eb779bd9665e8103b7c3d362ff91407be057410125ef412c49fcf47a36278c0

cd /home/xiaobo2010/hs-study && backend/.venv/bin/python - <<'PY'
import subprocess,json
src=subprocess.check_output(['git','show','HEAD:backend/app/schemas/math_bank.py'],text=True)
ns={'__name__':'h'}; exec(compile(src,'H','exec'),ns)
H=ns['GaokaoQuestionRecord']; H.model_rebuild(_types_namespace=ns)
n=ok=0
for l in open('/tmp/opencode/hs-math-supplement-20261127/proposed_delta_20261128.jsonl'):
    r=json.loads(l); n+=1
    out=H.model_validate(json.loads(json.dumps(r))).model_dump(mode='json')
    ok+=out['stem']['source']['content_hash']==r['stem']['source']['content_hash']
print('HEAD valid/hash-ok:',ok,'/',n); assert ok==n==31
PY

python3 /tmp/opencode/hs-math-supplement-20261127/validate_delta.py; echo "validate_delta EXIT=$?"
# 期望 0，summary.ok=true
```

## A.6 认证结论

**冻结版 `3eb779bd9665e8103b7c3d362ff91407be057410125ef412c49fcf47a36278c0` 无阻断：31/31 数学答案与推导通过，6 处要求修正全部到位，其余 25 条记录无额外语义编辑，字段/资产/归因边界通过。** 此前 4 条 conditional（sh q16、nb q10、nb q16、bj q15）全部关闭；可交 parent 进入 staging/prod。parent 仍负责 importer dry-run、revision 20261128 的 apply 与部署；本认证不构成生产写入授权。
