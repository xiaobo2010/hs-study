# 语文默写篇目分类与统编册次映射（DICTATION_CATALOG）

本文记录默写训练「册次 / 单元 / 课次」与「古文 / 古诗词 / 综合篇目」两类分类的依据、来源与已知差异。映射实现：`backend/app/services/dictation_catalog.py`（`TEXTBOOK_PLACEMENTS`）；前端分类词汇与 mock 目录：`src/lib/dictationCategories.ts`。

## 分类模型

- **册次（volume）**：现行统编人教版高中语文五册——必修上册、必修下册、选择性必修上册、选择性必修中册、选择性必修下册。
- **单元 / 课次**：仅标注「第X单元」「第X课」，不编造单元主题；每册末「古诗词诵读」为教材栏目，课次留空。
- **排序**：目录按 册内篇序（单元、课次、课内篇次）排序，古诗词诵读排在本册末；课标拓展排在五册之后；综合篇目最后。
- **体裁（genreClass）**：古文（prose）/ 古诗词（poetry）/ 综合篇目（composite）。只认 `data/seeds/chinese/gushiwen.md` 篇目清单的「文体」元数据映射（`TEXT_TYPE_GENRE_CLASS`），不按字面猜诗 / 文；文体未知、篇目不明或跨篇一律归「综合篇目」。
- **课标拓展（EXTENSION_VOLUME）**：课标 72 篇中未见于现行五册教材的篇目；**综合（FALLBACK_VOLUME）**：无法定位篇目的题目。

## 映射覆盖：53 教材篇目 / 19 课标拓展

课标 72 篇（文言文 32 + 诗词曲 40）中，53 篇落在现行五册教材内并标注册次/单元/课次，19 篇归「课标拓展」。定向测试 `tests/test_dictation_catalog.py::test_textbook_placements_cover_53_pieces_with_19_extensions` 精确校验 53/19 与映射键均存在于仓内目录。

不得强映射的例子（均为课标拓展，勿与教材近似篇目合并）：

- 《老子》八章 ≠ 教材《老子》四章
- 《孟子》一则 ≠ 教材「人皆有不忍人之心」
- 逍遥游 ≠ 教材「五石之瓠」

## 来源

- 教材目录（电子课本目录页）：`http://m.dzkbw.com/books/rjb/yuwen/` 下分册目录
  - `gzbxgysc/`（必修上册）、`gzbxxc/`（必修下册）、`gzxzxbxsc/`（选择性必修上册）、`gzxzxbxzc/`（选择性必修中册）、`gzxzxbxxc/`（选择性必修下册）
- 原书扫描（PDF）
  - `https://cdn.zizzs.com/1723516948150电子课本：新高一语文必修上册(1).pdf`
  - `https://aimg8.dlssyht.cn/u/2056134/ueditor/file/1029/2056134/1634308803415115.pdf`
- 篇名 / 作者 / 文体 / 课标模块：`data/seeds/chinese/gushiwen.md` 篇目清单（课标 72 篇），映射键一律用该清单标题。

## 已知差异与题名归一

- **《论语》十二章课次印次差异**：选择性必修上册《论语》十二章旧印次为第 4 课，所核对的现行目录为第 5 课。本映射按所核对现行目录标注（《论语》十二章 / 大学 = 选择性必修上册 第2单元 第5课）。
- **题名归一**（仓内标题 → 教材题名）：
  - `大学` —— 教材课题为「大学之道」，映射键仍用仓内标题 `大学`。
  - `离骚` —— 教材为「离骚（节选）」，映射键为 `离骚`。
  - `燕歌行` —— 教材为「燕歌行（并序）」，映射键为 `燕歌行`。
  - `过秦论（上）`、`归去来兮辞（并序）`、`琵琶行（并序）`、`归园田居（其一）`、`拟行路难（其四）` 等带括注标题与仓内标题一致。

## API 约定

- `GET /api/v1/chinese/dictation/catalog?kind=` 返回目录条目：`{ piece, author, volume, module, unit, lesson, genreClass }`。
- `GET /api/v1/chinese/dictation/queue` 支持 `volume` / `genre` / `piece` 筛选（先筛选后分页）；`module` 为 `volume` 的兼容别名，两者同值，语义均为册次（不是课标模块）。`difficulty` 查询参数保留兼容旧调用。
- `genreClass` 取值 `prose`（古文）/ `poetry`（古诗词）/ `composite`（综合篇目）。
