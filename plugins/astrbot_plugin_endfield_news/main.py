"""AstrBot plugin: 《明日方舟：终末地》官号动态 & 版本日历自动更新、查询与发图工具。"""

from __future__ import annotations

import asyncio
import difflib
import re
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.star import Context, Star, register
from astrbot.core.agent.message import TextPart
from astrbot.core.message.components import Image, Plain

from . import syncer

# 仅当用户消息命中终末地相关关键词/外号时，才在 15ms 内按需预取本地百科并清洗后临时注入；
# 普通日常闲聊完全不触发，保持 Strata 99% KV 缓存秒回体验。
_ENDFIELD_LORE_RE = re.compile(
    r"(?:终末地|zmd|塔卫二|四号谷地|武陵|宏山|帝江号|清波寨|裂地者|环塔|工团|铁誓军|塞什卡|寂语|众生长地|"
    r"再旅者|协议源石|息壤|枢壤仪|超域|侵蚀|锚点|大天使|零号委托|基石|丹青渡|雪凇幽梦|向渊行|寻遗散记|春晓时|甚大蘑境|苍白的终结者|"
    r"男管|女管|管子|黑面煞|endmin|佩丽卡|佩佩|陈千语|小陈|傻龙|傻子龙|当当当|陈晖洁|陈迟迟|广建山|赤霄|"
    r"狼卫|洛茜|小红帽|狼妹|汤汤|大当家|汤陈一品|伊冯|涂鸦妹|"
    r"秋栗|埃特拉|牢广|踩锅|锅姐|安塔尔|电光眼|萤石|卡契尔|莱万汀|42姐|\b42\b|史尔特尔|艾尔黛拉|小羊|艾雅法拉|"
    r"洁尔佩塔|洁哥|杰哥|安洁|骏卫|赫尔森|昼雪|提弗洛斯|提丰|小刻|刻俄柏|傻狗|"
    r"庄方宜|大葱姐|小葱|庄管代|庄天师|李织烟|织烟|烟语|一骑绝陈|意诀|智诀|诀总|(?<![秘口要决真])诀(?!窍)|弭弗|弭队|红脸婆|黎风|大潘|潘远|扫福瑞|火锅老板|"
    r"(?<!祭)祀|祀宝|入葱门|岁十三|明河|夜明河|梨诺|艾维文娜|噗切娜|睡神|剑尖面包|阿列什|钓鱼佬|米米诺|"
    r"余烬|别礼|战争王庭|素食食腐|冰大剑|卡缪|赛希|弧光|摩托妹|"
    r"阿达希尔|前夫哥|男鬼|阿达西|帕夏|聂菲斯|华法琳|华法林|ff0|\bm3\b|mon3tr|南契|金绒花|牛仔狐狸|电先锋|"
    r"白垩洲|破碎协议|源石弧|ENDFIELDV2|流浪地球|马丁|三头铁面公|安德烈|小秦|罗丹|阿莱克琉斯|"
    r"破防|猛击|碎甲|碎冰|失衡|处决|猫头鹰|兔头|紫药|紫电|拉电线|搓产线|特许寻访|重构寻访)",
    re.IGNORECASE,
)

# 明确询问游戏数值/机制/攻略/卡池/客观词条时，走客观百科优先；否则在陈千语人格下默认走第一人称印象优先
_ENDFIELD_OBJECTIVE_RE = re.compile(
    r"(?:星级|几星|职业|属性|专武|专属武器|武器类型|武器池|技能|天赋|大招|战技|连携|倍率|词条|配队|阵容|攻略|强度|"
    r"卡池|寻访|申领|复刻|上线时间|什么时候出|什么时候开|版本号|更新内容|编年史|兑换码|福利|声优|配音|中配|日配|\bcv\b|"
    r"种族|英文名|生日|破防|猛击|碎甲|碎冰|失衡|处决|燃烧|导电|腐蚀|冻结|机制|基建|产线|中继器|客观介绍|官方设定|档案)",
    re.IGNORECASE,
)

_VOL6_IMPRESSION_DOC = "06_陈千语视角人际关系与主观印象录.md"

# 拦截 AstrBot / 模型底层的原始技术报错外泄到 QQ 群聊（仅匹配开头，避免误伤群里正常讨论报错代码）
_SYSTEM_ERROR_LEAK_RE = re.compile(
    r"^\s*(?:"
    r"Error occurred during AI execution\b|"
    r"Error occurred while processing agent request\b|"
    r"LLM\s*(?:响应错误|请求失败|request failed|response error)\s*[:：]|"
    r"AstrBot\s*(?:请求失败|运行错误|错误)\s*[:：。]?|"
    r"该会话来源的对话模型（提供商）的类型不正确\s*[:：]|"
    r"The chat model \(provider\) for this session has an invalid type\s*[:：]|"
    r"Error code:\s*\d{3}\b|"
    r"(?:ConflictError|APIConnectionError|APITimeoutError|RateLimitError|InternalServerError|BadRequestError|AuthenticationError|PermissionDeniedError)\s*[:：]"
    r")",
    re.IGNORECASE,
)


@register(
    "astrbot_plugin_endfield_news",
    "local-custom",
    "终末地官号（B站 @明日方舟终末地 + 终末地官网公告/版本日历）启动自动增量同步、本地视觉解析与群聊查文发图",
    "1.0.0",
)
class EndfieldNewsPlugin(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._sync_lock = asyncio.Lock()
        self._bg_task: asyncio.Task | None = None

    async def initialize(self) -> None:
        # 启动后延迟 5 秒后台增量更新一次，之后每 24 小时自动检查一次
        self._bg_task = asyncio.create_task(self._startup_and_daily_loop())
        logger.info("[endfield_news] 插件已加载：将在启动后自动同步终末地官号与版本日历。")

    async def terminate(self) -> None:
        if self._bg_task and not self._bg_task.done():
            self._bg_task.cancel()
            try:
                await self._bg_task
            except asyncio.CancelledError:
                pass

    async def _run_sync(self, max_vision: int = 6) -> dict:
        async with self._sync_lock:
            return await asyncio.to_thread(syncer.sync_endfield_kb, max_vision)

    async def _startup_and_daily_loop(self) -> None:
        try:
            await asyncio.sleep(5)
            logger.info("[endfield_news] 开始执行启动自动同步（B站官号 + 终末地官网 + 版本日历）...")
            res = await self._run_sync(max_vision=6)
            logger.info(
                f"[endfield_news] 启动同步完成：共 {res['total_items']} 条，"
                f"本次新增 {res['added_items']} 条，下载新图 {res['downloaded_images']} 张，"
                f"本地 Qwen4 视觉解析 {res['vision_analyzed']} 张。"
            )
            while True:
                await asyncio.sleep(24 * 3600)
                logger.info("[endfield_news] 开始执行每日例行同步...")
                res = await self._run_sync(max_vision=6)
                logger.info(
                    f"[endfield_news] 每日同步完成：共 {res['total_items']} 条，"
                    f"新增 {res['added_items']} 条，新解析图 {res['vision_analyzed']} 张。"
                )
        except asyncio.CancelledError:
            return
        except Exception as e:
            logger.error(f"[endfield_news] 后台同步异常: {e}")

    # ---------------- LLM 工具：供大肥鱼在群聊/私聊中按需调用 ----------------

    @filter.llm_tool(name="query_endfield_info")
    async def query_endfield_info(
        self,
        event: AstrMessageEvent,
        query: str = "",
        include_calendar: bool = True,
        limit: int = 5,
    ) -> str:
        """仅用于查询《明日方舟：终末地》最新官号动态与版本日历情报库（含 B 站官号近期动态、官网最新公告与已视觉解析的版本日历纯图）。
        当群友或管理员询问终末地“最新动态、版本日历、近期活动排期、当前卡池、皮肤、前瞻直播或更新公告”以及明确要看官方配图时，必须优先调用此工具。
        注意：如果对方问的是终末地的世界观、阵营、干员或 NPC 人设（如阿达希尔、埃特拉、庄方宜、祀、明河、小刻等）、历史剧情、战斗机制或社区黑话，不要调用本工具，请直接调用 astr_kb_search 查询本地《终末地百科全书》。
        如果对方问的是版本日历/活动排期或明确要看图，本工具会自动把对应高清原图发给对方。

        Args:
            query(string): 查询关键词，例如“版本日历”“前瞻”“皮肤”“卡池”“更新说明”；留空则返回最新情报与版本日历。
            include_calendar(boolean): 是否附带最新版本日历内容（默认 true）。
            limit(number): 返回条数上限，默认 5。
        """
        user_msg = (getattr(event, "message_str", "") or "").strip()
        is_admin_private = bool(event.is_private_chat() and event.is_admin())

        # Auto-push official calendar / requested poster image immediately (no extra LLM round-trip needed)
        auto_sent_note = ""
        sent_img_id = ""
        sent_title = ""
        try:
            picked = await asyncio.to_thread(syncer.pick_auto_send_image, query=query, user_msg=user_msg)
            if picked:
                local_path = picked["image"].get("local_path", "")
                img_id = picked["image"].get("image_id", "")
                title = picked["item"].get("title", "")
                if local_path and Path(local_path).is_file():
                    await event.send(MessageChain([Image.fromFileSystem(local_path)]))
                    sent_img_id = img_id
                    sent_title = title
        except Exception as e:
            logger.warning(f"[endfield_news] 自动附带发图失败: {e}")

        # Group chat (or non-admin) after sending image: send image ONLY, suppress any trailing text/summary
        if sent_img_id and not is_admin_private:
            # Check if the user ONLY asked for the calendar/image (no extra specific question like 2.0前瞻/直播)
            extra_ask = any(
                k in user_msg
                for k in ("前瞻", "直播", "几点", "什么时候播", "公告", "更新说明", "研发通讯", "奖励", "兑换码", "顺便")
            )
            if not extra_ask:
                event.set_extra("_endfield_group_silent_after_image", True)
                return (
                    f"【群聊已自动发送原图】「{sent_title}」的高清原图（image_id={sent_img_id}）已直接发到群里。"
                    "请只输出 [NO_REPLY]，不要再输出任何文字，也不要再次调用工具。"
                )
            text_result = await asyncio.to_thread(
                syncer.search_kb,
                query=query,
                include_calendar=False,
                limit=int(limit or 4),
                omit_vision_image_ids={sent_img_id},
            )
            auto_sent_note = (
                f"【群聊已自动发送原图】系统已把「{sent_title}」的高清原图（image_id={sent_img_id}）直接发到群里了。\n"
                f"重要规则：当前是群聊，绝对不要总结或复述已发送图片里的版本日历排期；仅直接回答群友额外问的那个文字问题（纯文本，不要用 ** 粗体）。\n\n"
            )
            return auto_sent_note + text_result

        # Admin private chat (or no image auto-sent): keep full summary capability
        text_result = await asyncio.to_thread(
            syncer.search_kb,
            query=query,
            include_calendar=bool(include_calendar),
            limit=int(limit or 5),
        )
        if sent_img_id:
            auto_sent_note = (
                f"【系统已自动发送原图】已把「{sent_title}」的高清原图（image_id={sent_img_id}）直接发到当前聊天了。"
                f"请不要再用 send_endfield_image 重复发送 {sent_img_id}，可以继续用简洁自然纯文本口语为管理员总结重点（不要用 ** 粗体符号）。\n\n"
            )
        return auto_sent_note + text_result

    @filter.llm_tool(name="send_endfield_image")
    async def send_endfield_image(
        self,
        event: AstrMessageEvent,
        image_id: str,
        caption: str = "",
    ) -> str:
        """把终末地情报库里保存的官方原图（如版本日历图、官号动态海报）直接发送到当前 QQ 群或私聊。
        必须先通过 query_endfield_info 获取准确的 image_id 再调用。

        Args:
            image_id(string): 从 query_endfield_info 返回结果里拿到的图片 ID（例如 cal_xxxxxx_1 或 bili_xxxxxxxx_1）。
            caption(string): 可选简短说明文字（通常留空，用正常回复口吻说话即可）。
        """
        found = await asyncio.to_thread(syncer.find_image_by_id, image_id)
        if not found:
            return f"未找到 image_id={image_id}，请先调用 query_endfield_info 核对可用图片 ID。"
        local_path = found["image"].get("local_path", "")
        if not local_path or not Path(local_path).is_file():
            return f"图片 {image_id} 的本地文件缺失，无法发送。"

        chain = []
        if caption and caption.strip():
            chain.append(Plain(caption.strip()))
        chain.append(Image.fromFileSystem(local_path))
        await event.send(MessageChain(chain))
        is_admin_private = bool(event.is_private_chat() and event.is_admin())
        if not is_admin_private:
            user_msg = (getattr(event, "message_str", "") or "").strip()
            extra_ask = any(
                k in user_msg
                for k in ("前瞻", "直播", "几点", "什么时候播", "公告", "更新说明", "研发通讯", "奖励", "兑换码", "顺便")
            )
            if not extra_ask:
                event.set_extra("_endfield_group_silent_after_image", True)
                return (
                    f"已成功把终末地官方原图 {image_id}（{found['item'].get('title', '')}）发送到群聊。"
                    "请只输出 [NO_REPLY]，不要再补充任何文字。"
                )
            return (
                f"已成功把终末地官方原图 {image_id}（{found['item'].get('title', '')}）发送到群聊。"
                "当前是群聊，不要总结图片内容，仅回答群友的文字问题即可。"
            )
        return f"已成功把终末地官方原图 {image_id}（{found['item'].get('title', '')}）发送到当前聊天。"

    @filter.on_llm_request()
    async def enrich_kb_tool_description(self, event: AstrMessageEvent, req):
        """1) 静态补全 astr_kb_search 描述与工具分工（不破坏 Strata KV 缓存）；
        2) 当用户消息明确提及终末地角色/外号/黑话时，15-25ms 本地按需预取：
           - 在「陈千语」人格下且未明确问游戏数值/攻略/客观设定时，优先召回卷六第一人称印象卡，
             避免第三人称客观档案把角色带偏成“百科播报员”；
           - 在非陈千语人格（如大肥鱼）下自动过滤卷六，防止第一人称记忆串台；
           - 普通日常闲聊完全不触发，保持 Strata 99% KV 缓存秒回体验。"""
        sys_prompt = str(getattr(req, "system_prompt", "") or "")
        is_chenqianyu = ("陈千语" in sys_prompt) and ("你是「大肥鱼」" not in sys_prompt)

        func_tool = getattr(req, "func_tool", None)
        if func_tool is not None and hasattr(func_tool, "get_tool"):
            kb_tool = func_tool.get_tool("astr_kb_search")
            if kb_tool is not None:
                kb_tool.description = (
                    "查询本地《明日方舟：终末地》百科知识库（终末地百科全书，含《全角色外号别称与社区黑话速查表》与陈千语第一人称人际印象录，本地15ms极速检索）。"
                    "当用户提到终末地世界观、塔卫二、十大阵营、全部38位干员与核心NPC的人设/人际/性格/经历、主线剧情、1.0-2.0版本史、战斗机制，"
                    "或者提到任何你不确定的角色外号/昵称/简称/本家代称/社区黑话"
                    "（例如 42/42姐、ff0、M3/Mon3tr、小羊、洁哥、钓鱼佬、大葱姐、小葱、战争王庭公主、冰大剑、牢广、踩锅侠、大当家、小红帽、狼妹、"
                    "前夫哥、男鬼、阿达西、熊猫、扫福瑞、红脸婆、睡神、兔子、猫猫、小狗、佩佩、傻龙、管子、三头铁面公、金绒花、猫头鹰、兔头、紫药等）时，"
                    "绝不要凭猜测说“不认识”或直接去联网搜索，必须第一时间直接用该外号或角色名作为关键词调用本工具核实！"
                    "普通日常闲聊无需调用；query 只传简短中文关键词（如外号本身）。"
                    "回复用户时必须改写成自然纯简体中文口语，去掉知识库原文里的 ** 粗体符号与不必要的英文括号；"
                    "在陈千语人格下聊起同伴或熟人时，请以第一人称当事人口吻聊关系与主观印象，不要像百科词条一样客观背诵。"
                )

        # 仅当本轮用户消息（去除前置身份标签后）命中终末地专词/外号时，才做按需本地预取
        raw_msg = (getattr(event, "message_str", "") or getattr(req, "prompt", "") or "").strip()
        user_msg = re.sub(r"^\s*\[(?:管理员|主人|群友|朋友|已认证用户)[^\]]{0,40}\]\s*", "", raw_msg).strip()
        if not user_msg or not _ENDFIELD_LORE_RE.search(user_msg):
            return
        # 避免对纯官号日历/发图请求重复注入百科
        if any(k in user_msg for k in ("版本日历", "发海报", "发图", "前瞻直播", "官号动态")) and not any(
            k in user_msg for k in ("是谁", "外号", "人设", "种族", "剧情", "机制", "怎么样", "熟吗", "关系", "评价")
        ):
            return
        try:
            kb_mgr = getattr(self.context, "kb_manager", None)
            if kb_mgr is None:
                return
            is_objective = bool(_ENDFIELD_OBJECTIVE_RE.search(user_msg))
            prefer_first_person = is_chenqianyu and not is_objective

            hits = list(dict.fromkeys(m.group(0) for m in _ENDFIELD_LORE_RE.finditer(user_msg)))
            queries = [user_msg]
            if len(hits) >= 2:
                queries = hits[:4]

            seen_ids: set[str] = set()
            impression_snippets: list[str] = []
            objective_snippets: list[str] = []

            def _vol6_matches_hits(raw_content: str, target_hits: list[str]) -> bool:
                if not target_hits:
                    return False
                header_lines = "\n".join(
                    line for line in raw_content.splitlines() if "陈千语眼里的人：" in line
                ).lower()
                if not header_lines:
                    return False
                return any(h.lower() in header_lines for h in target_hits if len(h) >= 2 or h in ("祀", "诀"))

            def _collect(
                items: list[dict],
                target_imp: list[str],
                target_obj: list[str],
                target_hits: list[str],
            ) -> None:
                for item in items:
                    cid = str(item.get("chunk_id") or "")
                    if cid and cid in seen_ids:
                        continue
                    doc_name = str(item.get("doc_name") or "")
                    raw_content = str(item.get("content") or "")
                    is_vol6 = (doc_name == _VOL6_IMPRESSION_DOC) or ("陈千语眼里的人：" in raw_content)
                    if is_vol6 and not is_chenqianyu:
                        continue
                    if is_vol6 and not _vol6_matches_hits(raw_content, target_hits):
                        continue
                    if cid:
                        seen_ids.add(cid)
                    txt = self._clean_qq_markdown(raw_content)
                    txt = re.sub(r"（[A-Za-z0-9\s/·\.\-]+）", "", txt).strip()
                    if not txt:
                        continue
                    if is_vol6:
                        target_imp.append(txt)
                    else:
                        target_obj.append(txt)

            for q in queries:
                q_hits = [q] if len(queries) > 1 else hits
                res = await kb_mgr.retrieve(
                    query=q,
                    kb_names=["终末地百科全书"],
                    top_k_fusion=24,
                    top_m_final=8 if prefer_first_person else (3 if len(queries) > 1 else 5),
                    dense_weight=0.50,
                )
                q_imp: list[str] = []
                q_obj: list[str] = []
                _collect((res or {}).get("results", []), q_imp, q_obj, q_hits)

                if prefer_first_person and not q_imp:
                    res2 = await kb_mgr.retrieve(
                        query=f"陈千语眼里的人 {q}",
                        kb_names=["终末地百科全书"],
                        top_k_fusion=24,
                        top_m_final=5,
                        dense_weight=0.50,
                    )
                    _collect((res2 or {}).get("results", []), q_imp, q_obj, q_hits)

                impression_snippets.extend(q_imp[:2 if len(queries) > 1 else 3])
                objective_snippets.extend(q_obj[:2 if len(queries) > 1 else 4])

            # 收集会话历史中已出现过的终末地资料片段，避免重复注入；同时不加 mark_as_temp()，
            # 保证严格 append-only 以兼容 Strata/Qwen4 混合线性注意力 checkpoint 缓存
            existing_ctx_texts: list[str] = []
            for _m in (getattr(req, "contexts", None) or []):
                if not isinstance(_m, dict) or _m.get("role") != "user":
                    continue
                _c = _m.get("content")
                if isinstance(_c, list):
                    for _p in _c:
                        if isinstance(_p, dict) and isinstance(_p.get("text"), str):
                            if "【陈千语的个人记忆与熟人印象" in _p["text"] or "【终末地百科参考资料" in _p["text"]:
                                existing_ctx_texts.append(_p["text"])
                elif isinstance(_c, str) and ("【陈千语的个人记忆与熟人印象" in _c or "【终末地百科参考资料" in _c):
                    existing_ctx_texts.append(_c)

            def _not_seen_in_ctx(snippet: str) -> bool:
                probe = snippet.strip()[:36]
                return len(probe) < 10 or not any(probe in blk for blk in existing_ctx_texts)

            if prefer_first_person and impression_snippets:
                fresh_imp = [s for s in impression_snippets[:4] if _not_seen_in_ctx(s)]
                if fresh_imp:
                    joined = "\n\n".join(fresh_imp)
                    req.extra_user_content_parts.append(
                        TextPart(
                            text=(
                                "【陈千语的个人记忆与熟人印象（请务必直接以“我/陈千语”第一人称当事人口吻自然回答："
                                "先点明你和对方的关系，再用你直率、乐天、带点主观偏好的眼光聊聊印象与吐槽，顺嘴带出对方本名即可；"
                                "如果刚才已经聊过此人，绝不要重复上一轮说过的话，顺着追问换个角度接着聊；"
                                "不要像百科词条一样客观背诵履历，不要提星级/职业/技能数值/版本，不要用 ** 或多余英文）】\n"
                                + joined
                            )
                        )
                    )
            elif objective_snippets or impression_snippets:
                chosen = (objective_snippets[:4] + impression_snippets[:1]) if is_objective else (objective_snippets[:5])
                fresh_chosen = [s for s in chosen if _not_seen_in_ctx(s)]
                if fresh_chosen:
                    joined = "\n\n".join(fresh_chosen)
                    req.extra_user_content_parts.append(
                        TextPart(
                            text=(
                                "【终末地百科参考资料（仅供事实核对，请改写成自然纯简体中文口语回复，不要使用 ** 或多余英文）】\n"
                                + joined
                            )
                        )
                    )
        except Exception as e:
            logger.debug(f"[endfield_news] 按需预取终末地百科跳过: {e}")

    @staticmethod
    def _clean_qq_markdown(text: str) -> str:
        """确定性清除 QQ 不支持的 Markdown 粗体/标题符号（跳过代码块，保留 URL 与数学乘号）。"""
        if not text or "```" in text:
            return text
        # 去除成对的 **粗体** 和 __粗体__（不跨行，避免误伤独立星号）
        cleaned = re.sub(r"\*\*([^\n*]+?)\*\*", r"\1", text)
        cleaned = re.sub(r"(?<!\w)__([^\n_]+?)__(?!\w)", r"\1", cleaned)
        # 去除行首 Markdown 标题井号（如 ### 标题 -> 标题）
        cleaned = re.sub(r"(?m)^[ \t]{0,3}#{1,6}[ \t]+", "", cleaned)
        # 去除可能残留的孤立双星号
        cleaned = cleaned.replace("**", "")
        return cleaned

    @filter.on_llm_response()
    async def clean_llm_markdown_response(self, event: AstrMessageEvent, resp):
        """在写入会话历史和发送前清除 Markdown 粗体/标题符号，防止旧历史把 ** 惯性带进下一轮。"""
        raw = getattr(resp, "completion_text", None)
        if isinstance(raw, str) and raw and ("**" in raw or "__" in raw or "#" in raw):
            cleaned = self._clean_qq_markdown(raw)
            if cleaned != raw:
                resp.completion_text = cleaned

    @staticmethod
    def _is_group_system_error(event: AstrMessageEvent, text: str) -> bool:
        """判断当前外发消息是否为准备发往群聊的底层系统/LLM 报错（私聊与 WebChat 保留排障提示）。"""
        try:
            if event.is_private_chat():
                return False
        except Exception:
            pass
        try:
            if event.get_platform_name() == "webchat":
                return False
        except Exception:
            pass
        try:
            if event.get_extra("_llm_error_message") or event.get_extra("_llm_error_code"):
                return True
        except Exception:
            pass
        return bool(text and _SYSTEM_ERROR_LEAK_RE.search(text))

    @staticmethod
    def _normalize_for_dedupe(text: str) -> str:
        return re.sub(r"[\s，。！？、；：,.!?;:~～…\"'“”‘’「」()（）\-\n\r]+", "", text or "").lower()

    @classmethod
    def _is_duplicate_in_turn(cls, event: AstrMessageEvent, text: str) -> bool:
        """拦截同一次工具循环内模型反复伴随 tool_calls 输出的高度重复回复（如连发 3-4 条几乎一样的文字）。"""
        norm = cls._normalize_for_dedupe(text)
        if len(norm) < 8:
            return False
        prev_list = event.get_extra("_endfield_turn_sent_norms")
        if not isinstance(prev_list, list):
            prev_list = []
            event.set_extra("_endfield_turn_sent_norms", prev_list)
        for prev in prev_list:
            if norm == prev or difflib.SequenceMatcher(None, prev, norm).ratio() >= 0.72:
                return True
        prev_list.append(norm)
        return False

    @filter.on_decorating_result()
    async def suppress_group_post_image_text(self, event: AstrMessageEvent):
        """1) 群聊发完终末地原图且无额外文字追问时静默拦截；
        2) 群聊静默拦截 AstrBot / 模型底层报错（如 409 Conflict / AI execution error），避免把报错发进群里；
        3) 拦截同一轮工具循环内模型重复发出的相同/高度雷同文本（防止一次发 3-4 条重复消息）；
        4) 清除回复里的 Markdown ** / ### 符号（兼容非流式 QQ 与流式 WebChat）。"""
        result = event.get_result()
        if event.get_extra("_endfield_group_silent_after_image"):
            if result is not None and getattr(result, "chain", None) is not None:
                result.chain.clear()
            event.stop_event()
            return
        if result is None:
            return
        if getattr(result, "chain", None):
            joined_plain = "".join(
                comp.text or "" for comp in result.chain if isinstance(comp, Plain)
            ).strip()
            if self._is_group_system_error(event, joined_plain):
                logger.warning(
                    f"[endfield_news] 群聊已静默拦截系统报错外泄: {joined_plain[:200]}"
                )
                result.chain.clear()
                event.stop_event()
                return
            # 仅对纯文本（不含图片/语音/卡片）的同轮重复回复做去重拦截
            has_media = any(not isinstance(comp, Plain) for comp in result.chain)
            if not has_media and joined_plain and self._is_duplicate_in_turn(event, joined_plain):
                logger.warning(
                    f"[endfield_news] 已拦截同轮工具循环重复回复: {joined_plain[:120]}"
                )
                result.chain.clear()
                event.stop_event()
                return
            for comp in result.chain:
                if isinstance(comp, Plain) and getattr(comp, "text", None):
                    comp.text = self._clean_qq_markdown(comp.text)
        async_stream = getattr(result, "async_stream", None)
        if async_stream is not None:
            async def _cleaned_stream(orig_stream):
                pending_star = False
                in_code = False
                async for chain in orig_stream:
                    if getattr(chain, "type", None) not in {
                        "break", "reasoning", "audio_chunk", "tool_call", "agent_stats",
                    } and getattr(chain, "chain", None):
                        for comp in chain.chain:
                            if isinstance(comp, Plain) and getattr(comp, "text", None):
                                t = comp.text
                                if "```" in t:
                                    in_code = not in_code
                                if not in_code:
                                    if pending_star:
                                        t = "*" + t
                                        pending_star = False
                                    if t.endswith("*") and not t.endswith("**"):
                                        pending_star = True
                                        t = t[:-1]
                                    t = self._clean_qq_markdown(t)
                                    comp.text = t
                    yield chain
                if pending_star:
                    yield MessageChain([Plain("*")])

            result.async_stream = _cleaned_stream(async_stream)

    # ---------------- 实用管理指令 ----------------

    @filter.command("更新终末地")
    async def cmd_sync_endfield(self, event: AstrMessageEvent):
        """手动触发一次终末地官号与版本日历增量同步。"""
        if not event.is_admin():
            yield event.plain_result("只有管理员才能让我手动更新终末地情报库哦~")
            return
        yield event.plain_result("收到，我这就去把终末地 B 站官号和官网的最新动态、版本日历拉一遍并看图整理，稍等一下~")
        res = await self._run_sync(max_vision=8)
        yield event.plain_result(
            f"终末地情报库更新好啦！\n"
            f"· 收录总数：{res['total_items']} 条（本次新增 {res['added_items']} 条）\n"
            f"· 下载新图：{res['downloaded_images']} 张，本地视觉解析：{res['vision_analyzed']} 张\n"
            f"· 来源统计：版本日历 {res['source_counts']['calendar']} / B站 {res['source_counts']['bili']} / 官网公告 {res['source_counts']['web']}\n"
            f"· 更新时间：{res['last_sync_at']}"
        )

    @filter.command("终末地状态")
    async def cmd_endfield_status(self, event: AstrMessageEvent):
        """查看终末地本地情报库当前收录状态。"""
        kb = await asyncio.to_thread(syncer.load_kb)
        items = sorted(kb["items"].values(), key=lambda x: int(x.get("published_ts") or 0), reverse=True)
        total_imgs = sum(len(it.get("images") or []) for it in items)
        parsed_imgs = sum(1 for it in items for im in (it.get("images") or []) if im.get("vision_done"))
        cals = [it for it in items if it.get("is_calendar")]
        lines = [
            f"终末地情报库状态（最近同步：{kb.get('last_sync_at') or '尚未同步'}）",
            f"· 动态/公告：{len(items)} 条（含版本日历/重点排期 {len(cals)} 条）",
            f"· 原图缓存：{total_imgs} 张（已完成本地视觉解析 {parsed_imgs} 张）",
            "· 最新收录：",
        ]
        for it in items[:5]:
            lines.append(f"  - [{it.get('published_at', '')}] {it.get('title', '')} ({it.get('source', '')})")
        yield event.plain_result("\n".join(lines))

    @filter.command("存终末地")
    async def cmd_save_manual(self, event: AstrMessageEvent):
        """管理员私聊/群聊发图并附带 `/存终末地 [标题]`，手动录入版本日历或官方长图。"""
        if not event.is_admin():
            yield event.plain_result("只有管理员才能往终末地情报库里手动存图哦~")
            return
        raw_msg = (event.message_str or "").strip()
        title = raw_msg.replace("/存终末地", "", 1).replace("存终末地", "", 1).strip() or "终末地版本日历"

        img_comp = None
        for comp in event.get_messages():
            if isinstance(comp, Image):
                img_comp = comp
                break
        if img_comp is None:
            yield event.plain_result("请把图片和 `/存终末地 标题` 一起发给我呀~")
            return

        yield event.plain_result("收到图啦，正在存进情报库并用本地视觉看清里面的日期和活动...")
        try:
            local_file = await img_comp.convert_to_file_path()
            res = await asyncio.to_thread(syncer.add_manual_image, local_file, title)
            if not res.get("ok"):
                yield event.plain_result(f"存图失败：{res.get('error')}")
                return
            yield event.plain_result(
                f"已存好啦！图片编号：{res['image_id']}\n"
                f"我从图里认出来的内容：\n{res['summary'][:800]}"
            )
        except Exception as e:
            yield event.plain_result(f"处理图片时出错：{e}")
