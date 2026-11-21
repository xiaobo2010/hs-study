#!/usr/bin/env python3
"""记忆检索质量评测（M5 / 计划 §13.2）。设计说明与指标口径由主文档维护。

用法：
  backend/.venv/bin/python scripts/mem_eval.py --fake
  SILICONFLOW_API_KEY=... backend/.venv/bin/python scripts/mem_eval.py
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import json
import math
import os
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ai.memory_providers import MemoryProviderClient, MemoryProviderError
from app.db.base import Base
from app.models import MemoryChunk, MemoryItem, User
from app.services import memory_retrieval

MODEL_ID = "BAAI/bge-m3"
DIM = 1024


CORPUS: list[dict] = [
    {"id": "p1", "kind": "personal", "subject": None, "title": "背单词时间",
     "content": "用户偏好在早晨六点半起床后背单词，晚上容易犯困效率低。"},
    {"id": "p2", "kind": "personal", "subject": None, "title": "称呼别名",
     "content": "用户英文名叫 Alex，同学常叫他小艾。"},
    {"id": "p3", "kind": "personal", "subject": None, "title": "笔记习惯",
     "content": "用户偏好用蓝色荧光笔标注重点，复习时只看标注部分。"},
    {"id": "p4", "kind": "personal", "subject": None, "title": "自习地点",
     "content": "用户周末通常在图书馆自习，喜欢靠窗的位置。"},
    {"id": "p5", "kind": "personal", "subject": None, "title": "饮食注意",
     "content": "用户对花生过敏，学校食堂饭菜需要注意避开花生制品。"},
    {"id": "p6", "kind": "personal", "subject": None, "title": "数学薄弱点",
     "content": "用户数学薄弱环节是圆锥曲线，曾三次月考在此失分。"},
    {"id": "p7", "kind": "personal", "subject": None, "title": "口语考试计划",
     "content": "用户计划明年三月参加英语口语考试，正在准备自我介绍话题。"},
    {"id": "p8", "kind": "personal", "subject": None, "title": "睡前习惯",
     "content": "用户习惯睡前听英语播客，帮助入睡同时练听力。"},
    {"id": "w1", "kind": "writing_material", "subject": "chinese", "title": "屠呦呦与青蒿素",
     "content": "屠呦呦与青蒿素：适用角度「坚持与奉献」「科学精神」，来源可追溯至诺贝尔奖资料。"},
    {"id": "w2", "kind": "writing_material", "subject": "chinese", "title": "苏轼的旷达",
     "content": "苏轼多次被贬仍寄情山水诗文，适用角度「豁达面对逆境」「乐观」。"},
    {"id": "w3", "kind": "writing_material", "subject": "chinese", "title": "司马迁著史记",
     "content": "司马迁忍辱著《史记》：适用角度「逆境中坚守理想」「忍辱负重」。"},
    {"id": "w4", "kind": "writing_material", "subject": "chinese", "title": "史铁生与地坛",
     "content": "史铁生与《我与地坛》：残缺身体与健全灵魂，适用角度「生命意义」「母爱」。"},
    {"id": "w5", "kind": "writing_material", "subject": "chinese", "title": "袁隆平的稻田",
     "content": "袁隆平毕生研究杂交水稻，适用角度「务实」「专注」「脚踏实地」。"},
    {"id": "w6", "kind": "writing_material", "subject": "chinese", "title": "樊锦诗守敦煌",
     "content": "敦煌研究院樊锦诗扎根大漠守护石窟壁画，适用角度「文化传承」「择一事终一生」。"},
    {"id": "w7", "kind": "writing_material", "subject": "chinese", "title": "五四青年群像",
     "content": "五四运动青年群像：救亡图存、思想启蒙，适用角度「青年责任」「时代使命」。"},
    {"id": "w8", "kind": "writing_material", "subject": "chinese", "title": "屈原求索金句",
     "content": "「路漫漫其修远兮，吾将上下而求索」出自屈原《离骚》，适用角度「追求真理」「不懈探索」。"},
    {"id": "w9", "kind": "writing_material", "subject": "chinese", "title": "竹石金句",
     "content": "「千磨万击还坚劲，任尔东西南北风」出自郑燮《竹石》，适用角度「坚韧不拔」「定力」。"},
    {"id": "w10", "kind": "writing_material", "subject": "chinese", "title": "鲁迅孺子牛金句",
     "content": "「横眉冷对千夫指，俯首甘为孺子牛」出自鲁迅，适用角度「奉献与担当」。"},
    {"id": "w11", "kind": "writing_material", "subject": "chinese", "title": "爱迪生试错",
     "content": "爱迪生千次实验失败仍坚持寻找灯丝材料：适用角度「挫折」「试错精神」。"},
    {"id": "w12", "kind": "writing_material", "subject": "chinese", "title": "王阳明龙场悟道",
     "content": "王阳明龙场悟道：困境中转向内心求索，适用角度「反思」「心态转化」。"},
    {"id": "w13", "kind": "writing_material", "subject": "chinese", "title": "航天团队攻关",
     "content": "中国航天团队攻关北斗与嫦娥工程：适用角度「自主创新」「集体协作」。"},
    {"id": "w14", "kind": "writing_material", "subject": "chinese", "title": "芯片自主研发",
     "content": "芯片卡脖子背景下的自主研发故事：适用角度「科技自立自强」「危机意识」。"},
    {"id": "w15", "kind": "writing_material", "subject": "chinese", "title": "徐霞客考察地理",
     "content": "徐霞客三十年徒步考察地理：适用角度「实践出真知」「坚持」。"},
    {"id": "w16", "kind": "writing_material", "subject": "chinese", "title": "岳阳楼记金句",
     "content": "「先天下之忧而忧，后天下之乐而乐」出自范仲淹《岳阳楼记》，适用角度「家国情怀」「担当」。"},
    {"id": "m1", "kind": "math_note", "subject": "math", "title": "导数定义",
     "content": "导数定义 f'(x)=lim(Δx→0) [f(x+Δx)-f(x)]/Δx，本质是瞬时变化率。"},
    {"id": "m2", "kind": "math_note", "subject": "math", "title": "导数几何意义",
     "content": "导数的几何意义：f'(x0) 是曲线 y=f(x) 在点 (x0,f(x0)) 处切线的斜率。"},
    {"id": "m3", "kind": "math_note", "subject": "math", "title": "导数判单调性",
     "content": "用导数求函数单调性：f'(x)>0 区间递增，f'(x)<0 区间递减。"},
    {"id": "m4", "kind": "math_note", "subject": "math", "title": "导数求极值易错点",
     "content": "用导数求极值的易错点：f'(x0)=0 只是必要条件，还需检查左右符号变化。"},
    {"id": "m5", "kind": "math_note", "subject": "math", "title": "均值不等式适用条件",
     "content": "均值不等式 a+b≥2√(ab) 适用条件：a,b 均为正数，「一正二定三相等」缺一不可。"},
    {"id": "m6", "kind": "math_note", "subject": "math", "title": "等差数列求和",
     "content": "等差数列求和公式 Sn=n(a1+an)/2，推导用倒序相加法。"},
    {"id": "m7", "kind": "math_note", "subject": "math", "title": "等比数列求和易错点",
     "content": "等比数列求和 Sn=a1(1-q^n)/(1-q)，公比 q=1 时需单独讨论，易错点。"},
    {"id": "m8", "kind": "math_note", "subject": "math", "title": "二项式定理通项",
     "content": "二项式定理 (a+b)^n 展开通项 Tr+1=C(n,r)a^(n-r)b^r，求特定项系数用通项公式。"},
    {"id": "m9", "kind": "math_note", "subject": "math", "title": "椭圆定义与标准方程",
     "content": "椭圆定义：到两定点距离之和为常数 2a（2a>|F1F2|）；焦点在 x 轴时标准方程 x²/a²+y²/b²=1。"},
    {"id": "m10", "kind": "math_note", "subject": "math", "title": "双曲线定义与渐近线",
     "content": "双曲线定义：到两定点距离之差的绝对值为常数 2a（0<2a<|F1F2|）；渐近线方程 y=±(b/a)x。"},
    {"id": "m11", "kind": "math_note", "subject": "math", "title": "抛物线焦点准线",
     "content": "抛物线 y²=2px 焦点坐标 (p/2, 0)，准线 x=-p/2；定义是到焦点与准线距离相等。"},
    {"id": "m12", "kind": "math_note", "subject": "math", "title": "向量数量积",
     "content": "平面向量数量积 a·b=|a||b|cosθ，可用来求夹角与投影。"},
    {"id": "m13", "kind": "math_note", "subject": "math", "title": "三角诱导公式口诀",
     "content": "三角函数诱导公式口诀「奇变偶不变，符号看象限」。"},
    {"id": "m14", "kind": "math_note", "subject": "math", "title": "对数换底公式",
     "content": "对数换底公式 log_a b = ln b / ln a，用于比较不同底对数大小。"},
    {"id": "m15", "kind": "math_note", "subject": "math", "title": "独立事件概率",
     "content": "相互独立事件同时发生的概率 P(AB)=P(A)P(B)，注意与互斥事件区分。"},
    {"id": "m16", "kind": "math_note", "subject": "math", "title": "古典概型公式",
     "content": "古典概型公式 P=有利结果数/总结果数，要求每个基本事件等可能。"},
    {"id": "m17", "kind": "math_note", "subject": "math", "title": "复数除法易错点",
     "content": "复数四则运算易错点：除法需分子分母同乘共轭复数。"},
    {"id": "m18", "kind": "math_note", "subject": "math", "title": "错位相减法",
     "content": "数列错位相减法：适用于等差×等比结构求和，如 an=n·2^n。"},
    {"id": "e1", "kind": "math_note", "subject": "english", "title": "虚拟语气 if 条件句",
     "content": "虚拟语气 if 条件句：与现在事实相反用 if+过去式，主句 would+动词原形；与过去事实相反用 if+过去完成式，主句 would have+过去分词。"},
    {"id": "e2", "kind": "math_note", "subject": "english", "title": "since 与完成时",
     "content": "时态易错点：since 引导时间状语从句，主句用现在完成时。"},
    {"id": "e3", "kind": "math_note", "subject": "english", "title": "完形填空策略",
     "content": "完形填空策略：先通读掌握主旨，再结合上下文复现信息选词，最后回读验证。"},
    {"id": "e4", "kind": "math_note", "subject": "english", "title": "阅读主旨题技巧",
     "content": "阅读理解主旨题技巧：重点看首尾段和各段主题句，警惕以偏概全选项。"},
    {"id": "e5", "kind": "math_note", "subject": "english", "title": "议论文写作模板",
     "content": "写作模板：议论文三段式——引入话题、正反论证、总结立场；连接词 moreover/however/in conclusion。"},
    {"id": "e6", "kind": "math_note", "subject": "english", "title": "词根词缀",
     "content": "词根词缀：前缀 dis-/un-/im- 表否定，后缀 -tion/-ment 名词化，-able 形容词化。"},
    {"id": "e7", "kind": "math_note", "subject": "english", "title": "非谓语动词易错点",
     "content": "非谓语动词易错点：作状语时逻辑主语需与主句主语一致，否则用独立主格。"},
    {"id": "e8", "kind": "math_note", "subject": "english", "title": "口语自我介绍结构",
     "content": "英语口语自我介绍结构：greeting、name and grade、hobby、goal，注意语音语调自然。"},
    {"id": "e9", "kind": "math_note", "subject": "english", "title": "look forward to 用法",
     "content": "phrasal verbs: look forward to + doing（期待做某事），to 是介词后接动名词。"},
    {"id": "e10", "kind": "math_note", "subject": "english", "title": "听力训练方法",
     "content": "听力训练方法：精听（逐句听写）与泛听（播客磨耳朵）结合，坚持四周见效。"},
]

QUERIES: list[dict] = [
    {"id": "q01", "scenario": "cn_semantic_rewrite", "query": "我每天早上起来先背单词，晚上效率不行", "relevant": ["p1"]},
    {"id": "q02", "scenario": "cn_semantic_rewrite", "query": "我的英文名是什么", "relevant": ["p2"]},
    {"id": "q03", "scenario": "cn_semantic_rewrite", "query": "复习标注重点用什么颜色的笔", "relevant": ["p3"]},
    {"id": "q04", "scenario": "cn_semantic_rewrite", "query": "花生过敏要注意什么", "relevant": ["p5"]},
    {"id": "q05", "scenario": "cn_semantic_rewrite", "query": "睡前听播客的习惯", "relevant": ["p8"]},
    {"id": "q06", "scenario": "math_concept", "query": "导数的几何意义是什么", "relevant": ["m1", "m2"]},
    {"id": "q07", "scenario": "math_concept", "query": "怎么判断函数单调性", "relevant": ["m3"]},
    {"id": "q08", "scenario": "math_concept", "query": "均值不等式适用条件和易错点", "relevant": ["m5"]},
    {"id": "q09", "scenario": "math_concept", "query": "二项式定理展开式求系数", "relevant": ["m8"]},
    {"id": "q10", "scenario": "math_concept", "query": "椭圆定义焦点标准方程", "relevant": ["m9"]},
    {"id": "q11", "scenario": "math_concept", "query": "等比数列求和公比讨论", "relevant": ["m7"]},
    {"id": "q12", "scenario": "math_concept", "query": "独立事件同时发生概率公式", "relevant": ["m15"]},
    {"id": "q13", "scenario": "english_learning", "query": "虚拟语气 if 条件句与事实相反", "relevant": ["e1"]},
    {"id": "q14", "scenario": "english_learning", "query": "英语议论文写作模板连接词", "relevant": ["e5"]},
    {"id": "q15", "scenario": "english_learning", "query": "英语口语考试自我介绍", "relevant": ["e8", "p7"]},
    {"id": "q16", "scenario": "english_learning", "query": "英语听力精听泛听训练方法", "relevant": ["e10"]},
    {"id": "q17", "scenario": "english_learning", "query": "否定前缀 un dis im 后缀 tion able", "relevant": ["e6"]},
    {"id": "q18", "scenario": "cross_topic", "query": "坚持主题作文素材金句", "relevant": ["w9", "w11", "w15"]},
    {"id": "q19", "scenario": "cross_topic", "query": "青年责任时代使命素材", "relevant": ["w7"]},
    {"id": "q20", "scenario": "cross_topic", "query": "数列求和的方法总结", "relevant": ["m6", "m7", "m18"]},
    {"id": "q21", "scenario": "cross_topic", "query": "苏轼被贬后的豁达", "relevant": ["w2"]},
    {"id": "q22", "scenario": "short_query", "query": "导数", "relevant": ["m1", "m2", "m3", "m4"]},
    {"id": "q23", "scenario": "short_query", "query": "虚拟语气", "relevant": ["e1"]},
    {"id": "q24", "scenario": "short_query", "query": "过敏", "relevant": ["p5"]},
    {"id": "q25", "scenario": "long_query", "query": "准备英语口语考试，练习自我介绍，睡前听播客练听力", "relevant": ["p7", "p8", "e8", "e10"]},
    {"id": "q26", "scenario": "long_query", "query": "科技自立自强的作文素材，体现自主创新和集体协作的人物", "relevant": ["w13", "w14"]},
    {"id": "q27", "scenario": "long_query", "query": "圆锥曲线复习，椭圆双曲线抛物线的定义和易错点", "relevant": ["m9", "m10", "m11"]},
    {"id": "q28", "scenario": "long_query", "query": "如何用英语表达与过去事实相反的假设", "relevant": ["e1"]},
]


_RUN_RE = re.compile(r"[\u4e00-\u9fff]+|[a-z0-9]+")


def _is_cjk(char: str) -> bool:
    return "\u4e00" <= char <= "\u9fff"


def _tokens(text: str) -> list[str]:
    text = text.lower()
    tokens: list[str] = []
    for run in _RUN_RE.findall(text):
        if _is_cjk(run[0]):
            tokens.extend(run)
            tokens.extend(a + b for a, b in zip(run, run[1:]))
        else:
            tokens.append(run)
    return tokens


def fake_vector(text: str) -> list[float]:
    vector = [0.0] * DIM
    for token in _tokens(text):
        digest = hashlib.md5(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:8], "big") % DIM
        vector[index] += 1.0
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


class FakeEvalProvider:
    """确定性 fake：embed=词法哈希向量；rerank=查询 token 覆盖率排序；Dense-only 时 rerank 抛错。"""

    def __init__(self, rerank_enabled: bool):
        self.rerank_enabled = rerank_enabled

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [fake_vector(text) for text in texts]

    async def rerank(self, query: str, documents: list[str], top_n: int = 5):
        if not self.rerank_enabled:
            raise MemoryProviderError("MEM_UPSTREAM_UNAVAILABLE")
        query_tokens = set(_tokens(query))
        scored = []
        for index, doc in enumerate(documents):
            doc_tokens = set(_tokens(doc))
            overlap = len(query_tokens & doc_tokens) / max(len(query_tokens), 1)
            scored.append((index, overlap))
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_n]


class RealEvalProvider:
    """真实模式：直接调 SiliconFlow embed/rerank；Dense-only 时 rerank 抛错走降级路径。"""

    def __init__(self, rerank_enabled: bool):
        self._client = MemoryProviderClient()
        self.rerank_enabled = rerank_enabled

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return await self._client.embed_texts(texts)

    async def rerank(self, query: str, documents: list[str], top_n: int = 5):
        if not self.rerank_enabled:
            raise MemoryProviderError("MEM_UPSTREAM_UNAVAILABLE")
        return await self._client.rerank(query, documents, top_n)




def recall_at_k(relevant: list[str], ranked: list[str], k: int) -> float:
    if not relevant:
        return 0.0
    return len(set(ranked[:k]) & set(relevant)) / len(set(relevant))


def mrr_at_k(relevant: list[str], ranked: list[str], k: int) -> float:
    relevant_set = set(relevant)
    for rank, memory_id in enumerate(ranked[:k], start=1):
        if memory_id in relevant_set:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(relevant: list[str], ranked: list[str], k: int) -> float:
    relevant_set = set(relevant)
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, memory_id in enumerate(ranked[:k], start=1)
        if memory_id in relevant_set
    )
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(k, len(relevant_set)) + 1))
    return dcg / ideal if ideal else 0.0


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = min(int(fraction * (len(ordered) - 1)), len(ordered) - 1)
    return ordered[position]


def aggregate_metrics(samples: list[dict]) -> dict:
    latencies = [s["latency_ms"] for s in samples]
    count = len(samples) or 1
    return {
        "recall_at_20": round(statistics.fmean(s["recall_at_20"] for s in samples), 4),
        "mrr_at_10": round(statistics.fmean(s["mrr_at_10"] for s in samples), 4),
        "ndcg_at_5": round(statistics.fmean(s["ndcg_at_5"] for s in samples), 4),
        "no_result_rate": round(sum(1 for s in samples if s["no_result"]) / count, 4),
        "degraded_count": sum(1 for s in samples if s["degraded"]),
        "latency_ms_p50": round(percentile(latencies, 0.50), 2),
        "latency_ms_p95": round(percentile(latencies, 0.95), 2),
    }


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def dense_ranked_ids(query_vector: list[float], corpus_vectors: dict[str, list[float]]) -> list[str]:
    """Dense 阶段条目级排序（评测集每条目单 chunk，等价于召回阶段排序）。"""
    scored = [
        (cosine(query_vector, vector), corpus_id)
        for corpus_id, vector in corpus_vectors.items()
    ]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [corpus_id for _score, corpus_id in scored]




async def seed_corpus(session_factory, provider) -> tuple[int, dict[str, list[float]], dict[int, str]]:
    """写入评测语料，返回 (user_id, 语料向量, memory_id→语料id 映射)。"""
    corpus_vectors: dict[str, list[float]] = {}
    id_map: dict[int, str] = {}
    async with session_factory() as db:
        user = User(authentik_uid="uid-mem-eval", username="mem-eval", role="student", plan="owner")
        db.add(user)
        await db.flush()
        embed_inputs = [entry["title"] + " " + entry["content"] for entry in CORPUS]
        vectors = await provider.embed_texts(embed_inputs)
        if len(vectors) != len(CORPUS):
            raise RuntimeError(f"embedding count mismatch: {len(vectors)} != {len(CORPUS)}")
        for entry, vector in zip(CORPUS, vectors):
            content_hash = hashlib.sha256(entry["content"].encode("utf-8")).hexdigest()
            item = MemoryItem(
                user_id=user.id,
                kind=entry["kind"],
                subject=entry["subject"],
                title=entry["title"],
                content=entry["content"],
                status="active",
                content_hash=content_hash,
                latest_revision=1,
                active_revision=1,
                embedding_model=MODEL_ID,
            )
            db.add(item)
            await db.flush()
            db.add(
                MemoryChunk(
                    memory_id=item.id,
                    user_id=user.id,
                    revision=1,
                    chunk_index=0,
                    content=entry["content"],
                    token_count=len(entry["content"]),
                    content_hash=content_hash,
                    embedding=vector,
                    embedding_model=MODEL_ID,
                )
            )
            corpus_vectors[entry["id"]] = vector
            id_map[item.id] = entry["id"]
        await db.commit()
        return user.id, corpus_vectors, id_map


async def run_mode(session_factory, user_id: int, provider, corpus_vectors: dict, id_map: dict) -> list[dict]:
    samples: list[dict] = []
    for query in QUERIES:
        query_vector = (await provider.embed_texts([query["query"]]))[0]
        dense_ranked = dense_ranked_ids(query_vector, corpus_vectors)
        started = time.monotonic()
        async with session_factory() as db:
            result = await memory_retrieval.search_memory(db, user_id, query["query"], None, 10)
        elapsed_ms = (time.monotonic() - started) * 1000
        ranked_ids = [id_map.get(row["memory_id"], str(row["memory_id"])) for row in result["results"]]
        samples.append(
            {
                "query_id": query["id"],
                "scenario": query["scenario"],
                "recall_at_20": recall_at_k(query["relevant"], dense_ranked, 20),
                "mrr_at_10": mrr_at_k(query["relevant"], ranked_ids, 10),
                "ndcg_at_5": ndcg_at_k(query["relevant"], ranked_ids, 5),
                "no_result": not result["results"],
                "degraded": bool(result["meta"]["degraded"]),
                "latency_ms": elapsed_ms,
            }
        )
    return samples


def per_scenario(samples: list[dict]) -> dict:
    grouped: dict[str, list[dict]] = {}
    for sample in samples:
        grouped.setdefault(sample["scenario"], []).append(sample)
    return {scenario: aggregate_metrics(rows) for scenario, rows in sorted(grouped.items())}


def print_summary(mode: str, dense_only: dict, dense_rerank: dict) -> None:
    print(f"\n=== 记忆检索评测（{mode}） ===")
    print(f"{'指标':<18}{'Dense-only':>14}{'Dense+Rerank':>16}")
    rows = [
        ("Recall@20", "recall_at_20"),
        ("MRR@10", "mrr_at_10"),
        ("nDCG@5", "ndcg_at_5"),
        ("无结果率", "no_result_rate"),
        ("p50 延迟(ms)", "latency_ms_p50"),
        ("p95 延迟(ms)", "latency_ms_p95"),
    ]
    for label, key in rows:
        print(f"{label:<18}{dense_only[key]:>14}{dense_rerank[key]:>16}")
    print(f"{'degraded 次数':<16}{dense_only['degraded_count']:>14}{dense_rerank['degraded_count']:>16}")


def _unique_default_db() -> Path:
    base = Path("/tmp/opencode")
    try:
        base.mkdir(parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix="mem_eval-", dir=str(base)))
    except OSError:
        directory = Path(tempfile.mkdtemp(prefix="mem_eval-"))
    return directory / "eval.db"


def _explicit_db(raw: str) -> Path:
    path = Path(raw)
    if path.is_symlink():
        raise ValueError(f"数据库路径是 symlink，拒绝使用：{path}")
    if path.resolve().exists():
        raise ValueError(f"数据库文件已存在，拒绝覆盖（本工具不提供覆盖/force）：{path}")
    return path


async def main_async(args: argparse.Namespace) -> int:
    if not args.fake and not os.environ.get("SILICONFLOW_API_KEY"):
        print("真实模式需要环境变量 SILICONFLOW_API_KEY（或用 --fake）", file=sys.stderr)
        return 2

    if args.db:
        try:
            db_path = _explicit_db(args.db)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
    else:
        db_path = _unique_default_db()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    url = f"sqlite+aiosqlite:///{db_path}"
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    mode = "fake" if args.fake else "real"
    provider_cls = FakeEvalProvider if args.fake else RealEvalProvider

    seed_provider = provider_cls(rerank_enabled=True)
    user_id, corpus_vectors, id_map = await seed_corpus(session_factory, seed_provider)

    dense_only_provider = provider_cls(rerank_enabled=False)
    memory_retrieval.set_provider_client(lambda: dense_only_provider)
    dense_only_samples = await run_mode(
        session_factory, user_id, dense_only_provider, corpus_vectors, id_map
    )

    dense_rerank_provider = provider_cls(rerank_enabled=True)
    memory_retrieval.set_provider_client(lambda: dense_rerank_provider)
    dense_rerank_samples = await run_mode(
        session_factory, user_id, dense_rerank_provider, corpus_vectors, id_map
    )

    dense_only = aggregate_metrics(dense_only_samples)
    dense_rerank = aggregate_metrics(dense_rerank_samples)
    report = {
        "mode": mode,
        "model": MODEL_ID,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "corpus_size": len(CORPUS),
        "query_count": len(QUERIES),
        "dense_only": dense_only,
        "dense_rerank": dense_rerank,
        "per_scenario": {
            "dense_only": per_scenario(dense_only_samples),
            "dense_rerank": per_scenario(dense_rerank_samples),
        },
        "samples": {"dense_only": dense_only_samples, "dense_rerank": dense_rerank_samples},
        "notes": [
            "fake 模式向量为确定性词法哈希，指标仅验证评测管线正确性，不代表真实检索质量",
            "Dense-only 走 rerank 不可用降级路径（degraded=true），Dense+Rerank 为完整链路",
            "Recall@20 取自 Dense 阶段条目级排序（评测集每条目单 chunk）",
            "每条 query 在单次模式内 embed 调用两次：指标侧 Dense 排序一次、search_memory 内部一次"
            "（服务不接受预计算查询向量）；fake 模式零成本，真实模式查询侧 embed 上游调用翻倍",
            "延迟边界：计时自打开 DB session 起、至 search_memory 返回止，含 count/下推查询、embed 外呼、"
            "rerank；不含指标侧 Dense 排序计算与语料 seed",
        ],
        "db": str(db_path),
    }

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print_summary(mode, dense_only, dense_rerank)
    print(f"\n语料 {len(CORPUS)} 条 / 查询 {len(QUERIES)} 条；评测库 {db_path}")
    print(f"JSON 报告已写入 {out_path}")
    await engine.dispose()
    return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="记忆检索质量评测（M5）")
    parser.add_argument("--fake", action="store_true", help="确定性 fake 向量模式（CI/冒烟）")
    parser.add_argument(
        "--db",
        default=None,
        help="评测数据库文件路径；已存在一律拒绝覆盖（含 symlink）。缺省为唯一临时目录",
    )
    parser.add_argument("--out", default="/tmp/opencode/mem_eval_report.json", help="JSON 报告输出路径")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
