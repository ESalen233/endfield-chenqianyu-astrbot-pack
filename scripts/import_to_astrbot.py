#!/usr/bin/env python3
"""一键导入《明日方舟：终末地》陈千语人设卡 + 六卷百科全书知识库到 AstrBot（v4.30+）。

功能说明：
1. 登录本地或远程 AstrBot Dashboard API；
2. 读取 persona/陈千语-system-prompt.txt，自动创建或热更新「陈千语」人设卡；
3. 创建（或重建）「终末地百科全书」知识库，按最优分块参数（chunk_size=480, chunk_overlap=60）
   批量上传 knowledge_base/ 下的全部 6 卷 Markdown（含卷六陈千语第一人称人际印象录）并轮询等待索引完成；
4. 自动写入推荐的混合检索配置：
   - kb_names = ["终末地百科全书"]
   - kb_agentic_mode = True   （按需检索，保护本地引擎 KV 缓存不掉速）
   - kb_dense_weight = 0.50   （50% 语义 + 50% BM25 词法，保障生僻外号 100% 命中）
   - kb_final_top_k = 5

使用示例：
    python scripts/import_to_astrbot.py ^
        --base-url http://127.0.0.1:6185 ^
        --username astrbot ^
        --password YOUR_PASSWORD ^
        --embedding-id local_bge_a1 ^
        --activate-persona
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
PERSONA_NAME = "陈千语"
PERSONA_PROMPT_FILE = REPO_ROOT / "persona" / "陈千语-system-prompt.txt"
KB_NAME = "终末地百科全书"
KB_DIR = REPO_ROOT / "knowledge_base"
KB_FILES = [
    "01_世界观与各大势力设定.md",
    "02_全干员完整档案_上_终末地与罗德岛.md",
    "03_全干员完整档案_下_各大阵营与核心NPC.md",
    "04_主线剧情_全版本编年史与机制黑话.md",
    "05_全角色外号别称与社区黑话速查表.md",
    "06_陈千语视角人际关系与主观印象录.md",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="一键导入陈千语人设卡与《终末地百科全书》六卷知识库到 AstrBot"
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("ASTRBOT_URL", "http://127.0.0.1:6185"),
        help="AstrBot Dashboard 地址（默认 http://127.0.0.1:6185）",
    )
    parser.add_argument(
        "--username",
        default=os.environ.get("ASTRBOT_USERNAME", "astrbot"),
        help="AstrBot 管理页用户名（默认 astrbot）",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("ASTRBOT_PASSWORD", ""),
        help="AstrBot 管理页密码（也可通过环境变量 ASTRBOT_PASSWORD 传入）",
    )
    parser.add_argument(
        "--embedding-id",
        default=os.environ.get("ASTRBOT_EMBEDDING_ID", "local_bge_a1"),
        help="已在 AstrBot 配置好的 Embedding 提供商 ID（默认 local_bge_a1）",
    )
    parser.add_argument(
        "--activate-persona",
        action="store_true",
        help="导入后立即将默认人格切换为「陈千语」",
    )
    parser.add_argument(
        "--recreate-kb",
        action="store_true",
        help="若已存在同名「终末地百科全书」，先删除旧库再重建导入",
    )
    return parser.parse_args()


def login(session: requests.Session, base_url: str, username: str, password: str) -> None:
    if not password:
        raise SystemExit("错误：请通过 --password 或环境变量 ASTRBOT_PASSWORD 提供管理页密码。")
    resp = session.post(
        f"{base_url}/api/auth/login",
        json={"username": username, "password": password},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("status") != "ok":
        raise SystemExit(f"登录 AstrBot 失败：{data}")
    token = data["data"]["token"]
    session.headers["Authorization"] = f"Bearer {token}"
    print(f"[1/4] 已登录 AstrBot Dashboard: {base_url}")


def upsert_persona(session: requests.Session, base_url: str) -> None:
    prompt_text = PERSONA_PROMPT_FILE.read_text(encoding="utf-8").strip()
    plist = session.get(f"{base_url}/api/persona/list", timeout=15).json().get("data", [])
    exists = any(p.get("persona_id") == PERSONA_NAME for p in plist)
    endpoint = "/api/persona/update" if exists else "/api/persona/create"
    payload = {
        "persona_id": PERSONA_NAME,
        "system_prompt": prompt_text,
    }
    if not exists:
        payload["begin_dialogs"] = []
    res = session.post(f"{base_url}{endpoint}", json=payload, timeout=20).json()
    if res.get("status") != "ok":
        raise SystemExit(f"导入人设卡失败：{res}")
    action = "更新" if exists else "创建"
    print(f"[2/4] 已成功{action}人设卡「{PERSONA_NAME}」（{len(prompt_text)} 字）")


def import_knowledge_base(
    session: requests.Session,
    base_url: str,
    embedding_id: str,
    recreate: bool,
) -> None:
    kbs = (
        session.get(f"{base_url}/api/kb/list", params={"page": 1, "page_size": 50}, timeout=15)
        .json()
        .get("data", {})
        .get("items", [])
    )
    existing = next((x for x in kbs if x.get("kb_name") == KB_NAME), None)
    kb_id = None

    if existing and recreate:
        session.post(f"{base_url}/api/kb/delete", json={"kb_id": existing["kb_id"]}, timeout=30)
        existing = None
        print(f"      已删除旧知识库「{KB_NAME}」，准备重建...")

    if existing:
        kb_id = existing["kb_id"]
        # 仅替换本包内对应的 5 篇文档
        docs = (
            session.get(
                f"{base_url}/api/kb/document/list",
                params={"kb_id": kb_id, "page": 1, "page_size": 100},
                timeout=15,
            )
            .json()
            .get("data", {})
            .get("items", [])
        )
        for d in docs:
            if d.get("doc_name") in KB_FILES:
                session.post(
                    f"{base_url}/api/kb/document/delete",
                    json={"kb_id": kb_id, "doc_id": d["doc_id"]},
                    timeout=20,
                )
        print(f"[3/4] 复用已有知识库「{KB_NAME}」({kb_id})，准备更新 6 卷文档...")
    else:
        cr = session.post(
            f"{base_url}/api/kb/create",
            json={
                "kb_name": KB_NAME,
                "description": (
                    "《明日方舟：终末地》完整设定百科：塔卫二世界观、10大势力、38名可游玩干员"
                    "（1.0至2.0苍白的终结者）与阿达希尔/M3等核心NPC、主线剧情、版本编年史、机制外号与陈千语第一人称人际印象录。"
                ),
                "emoji": "📘",
                "embedding_provider_id": embedding_id,
                "chunk_size": 480,
                "chunk_overlap": 60,
                "top_k_dense": 20,
                "top_k_sparse": 20,
                "top_m_final": 5,
            },
            timeout=30,
        ).json()
        if cr.get("status") != "ok":
            raise SystemExit(
                f"创建知识库失败：{cr}\n请确认嵌入模型 ID '{embedding_id}' 已在 AstrBot 模型提供商中启用。"
            )
        kb_id = cr["data"]["kb_id"]
        print(f"[3/4] 已创建知识库「{KB_NAME}」({kb_id})，开始上传 6 卷 Markdown...")

    handles = []
    files_payload = []
    try:
        for fn in KB_FILES:
            fpath = KB_DIR / fn
            if not fpath.is_file():
                raise SystemExit(f"缺少知识库文件：{fpath}")
            fobj = open(fpath, "rb")
            handles.append(fobj)
            files_payload.append(("file", (fn, fobj, "text/markdown")))
        ur = session.post(
            f"{base_url}/api/kb/document/upload",
            data={
                "kb_id": kb_id,
                "chunk_size": "480",
                "chunk_overlap": "60",
                "batch_size": "8",
                "tasks_limit": "2",
                "max_retries": "3",
            },
            files=files_payload,
            timeout=60,
        ).json()
    finally:
        for fobj in handles:
            fobj.close()

    if ur.get("status") != "ok":
        raise SystemExit(f"上传知识库文档失败：{ur}")
    task_id = ur["data"]["task_id"]

    # 轮询上传与向量化进度
    for _ in range(240):
        pr = session.get(
            f"{base_url}/api/kb/document/upload/progress",
            params={"task_id": task_id},
            timeout=15,
        ).json()
        status = pr.get("data", {}).get("status")
        if status == "completed":
            res = pr["data"].get("result", {})
            print(
                f"      索引完成：成功 {res.get('success_count')}/{res.get('total')} 篇，"
                f"失败 {res.get('failed_count')} 篇。"
            )
            break
        if status == "failed":
            raise SystemExit(f"知识库向量化失败：{pr}")
        time.sleep(0.5)
    else:
        raise SystemExit("等待知识库索引超时，请在 AstrBot 后台查看状态。")

    stats = session.get(f"{base_url}/api/kb/stats", params={"kb_id": kb_id}, timeout=15).json()["data"]
    print(f"      当前统计：{stats.get('doc_count')} 篇文档 / {stats.get('chunk_count')} 个语义块")


def update_astrbot_config(session: requests.Session, base_url: str, activate_persona: bool) -> None:
    cfg = session.get(f"{base_url}/api/config/abconf", params={"id": "default"}, timeout=15).json()["data"]["config"]
    kb_names = list(cfg.get("kb_names") or [])
    if KB_NAME not in kb_names:
        kb_names.append(KB_NAME)
    cfg["kb_names"] = kb_names
    cfg["kb_agentic_mode"] = True
    cfg["kb_final_top_k"] = 5
    cfg["kb_dense_weight"] = 0.50

    if activate_persona:
        cfg.setdefault("agent", {}).setdefault("config", {}).setdefault("persona", {})["persona_id"] = PERSONA_NAME

    ur = session.post(
        f"{base_url}/api/config/astrbot/update",
        json={"conf_id": "default", "config": cfg},
        timeout=20,
    ).json()
    if ur.get("status") != "ok":
        raise SystemExit(f"更新 AstrBot 配置失败：{ur}")
    print(
        f"[4/4] 已热更新默认配置：kb_names={kb_names}, kb_agentic_mode=True, "
        f"kb_dense_weight=0.50" + (f", 默认人格={PERSONA_NAME}" if activate_persona else "")
    )
    print("\n全部完成！若是从旧人格切换而来，请在对应聊天窗口发送一次 /reset 清空旧上下文。")


def main() -> None:
    args = parse_args()
    base_url = args.base_url.rstrip("/")
    session = requests.Session()
    login(session, base_url, args.username, args.password)
    upsert_persona(session, base_url)
    import_knowledge_base(session, base_url, args.embedding_id, args.recreate_kb)
    update_astrbot_config(session, base_url, args.activate_persona)


if __name__ == "__main__":
    main()
