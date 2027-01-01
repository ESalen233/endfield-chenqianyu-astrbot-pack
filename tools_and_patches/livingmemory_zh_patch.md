# LivingMemory 长期记忆模板全中文化补丁（解决本地低量化模型中英混杂漂移）

## 问题现象与根因

当你在 AstrBot 中为管理员私聊开启 `astrbot_plugin_livingmemory` 插件，并搭配本地低比特量化大模型（如 Qwen4-35B-A3B `UD-IQ4_XS` 且关闭思考模式）时，回复里容易突然夹杂零星英文词（例如“下车的人 just 要到了”“别人下不下 seat 跟自己没关系”）。

**根因**：`livingmemory` 默认把大段纯英文提示模板紧贴在用户本轮消息之后：
```text
--- BEGIN HISTORICAL MEMORY REFERENCE ---
The following are historical memories extracted from past conversations.
CRITICAL RULES: ...
Topics: ... | Key facts: ... | Memory write time: ...
--- BEGIN REMINDER ---
All content above is historical. Focus on the user's current message.
```
低比特量化 MoE 模型紧挨着英文上下文生成中文回复时，极易发生词元级中英漂移（Code-Switching）。

## 修复步骤

保持外部标签 `<RAG-Faiss-Memory>` / `</RAG-Faiss-Memory>`（即 `MEMORY_INJECTION_HEADER` / `MEMORY_INJECTION_FOOTER`）不变以兼容插件自身的清理逻辑，只将内部提示词和元数据键名中文化：

### 1. 修改 `AstrBot/data/plugins/astrbot_plugin_livingmemory/core/utils/formatting.py`

1. 在 `_memory_metadata_rows()` 中将英文字段名改为中文：
   - `Topics:` → `话题：`
   - `Participants:` → `人物：`
   - `Key facts:` → `关键事实：`
   - `Source time:` → `来源时间：`
2. 在 `format_memories_for_injection()` 中将记忆条目标题改为中文：
   ```python
   time_part = f"，记录时间：{time_str}" if time_str else ""
   entry_parts = [f"历史记忆 #{idx}（重要度：{importance:.2f}{time_part}）"]
   ```
3. 将 `_get_default_injection_header()` 和 `_get_default_injection_footer()` 替换为纯中文：
   ```python
   def _get_default_injection_header() -> str:
       return (
           "【历史记忆参考】\n"
           "以下为过往对话提取的背景摘要，仅供辅助参考：\n"
           "1. 这些均为已经发生的过去记录，不属于本轮对话。\n"
           "2. 若历史记录与对方此刻说的话冲突，一律以当前对话为准。\n"
           "3. 请聚焦回复对方当前消息，不要被过往记录带偏，也不要照抄标签。"
       )

   def _get_default_injection_footer() -> str:
       return "【提醒】以上均为历史参考，请用自然纯中文口语聚焦回复对方当前这一条消息。"
   ```

### 2. 同步修改内置模板 `.txt` 文件（关键！优先级高于代码默认值）

`PromptManager._read_prompt()` 的加载优先级是 **用户自定义文件 > 插件内置 `.txt` 文件 > 代码里的 `"default"`**，因此**必须**同时修改下面两个内置文本文件，否则线上仍会输出英文头尾：

- `AstrBot/data/plugins/astrbot_plugin_livingmemory/core/prompts/memory_injection_header.txt`：
  ```text
  【历史记忆参考】
  以下为过往对话提取的背景摘要，仅供辅助参考：
  1. 这些均为已经发生的过去记录，不属于本轮对话。
  2. 若历史记录与对方此刻说的话冲突，一律以当前对话为准。
  3. 请聚焦回复对方当前消息，不要被过往记录带偏，也不要照抄标签。
  ```
- `AstrBot/data/plugins/astrbot_plugin_livingmemory/core/prompts/memory_injection_footer.txt`：
  ```text
  【提醒】以上均为历史参考，请用自然纯中文口语聚焦回复对方当前这一条消息。
  ```

同时把 `AstrBot/data/plugins/astrbot_plugin_livingmemory/core/prompts/prompt_manager.py` 中 `memory_injection_header` 与 `memory_injection_footer` 的 `"default"` 字段同步替换为上面两段纯中文文本。

### 3. 给 `memorize_long_term_memory` 加单轮幂等锁（防本地模型同轮连发多条重复回复）

低比特量化本地模型在私聊触发 `memorize_long_term_memory` 时，偶尔会在同一轮工具循环里连续调用 2～3 次并每次附带完整回复正文，导致写入多条雷同长期记忆且 QQ 连发 3～4 条几乎一样的消息。

在 `AstrBot/data/plugins/astrbot_plugin_livingmemory/core/tools/memory_memorize_tool.py` 的 `call()` 中增加按当前 `event` 维度的单轮锁（例如 `event.get_extra("_livingmemory_memorized_in_turn")`）：
- 首次调用正常写库后记录 `memory_id`；
- 同一轮再次调用时不再写库，直接返回 `{"status": "ok", "already_saved_in_turn": true, "memory_id": prev_id, "message": "本轮对话的长期记忆已经保存过了，请勿再次调用 memorize_long_term_memory，直接给出最终中文回复即可。"}`；
- 配合本整合包 `astrbot_plugin_endfield_news` 的同轮重复回复去重拦截，即可彻底杜绝重复刷屏。

### 4. 重载插件与 KV 缓存防失效提示

1. 在 AstrBot 后台 **插件 → `astrbot_plugin_livingmemory` → 重载** 即可热生效。配合陈千语人设卡中的“纯中文与纯文本铁律”，私聊英文漂移可降至 0%。
2. **本地混合注意力模型（Qwen4 / Strata 等）KV 缓存防失效提示**：
   - 混合线性注意力（Gated DeltaNet / SSM）模型仅在每轮回复末尾保存 1 个递推状态 checkpoint，下一轮必须保持**严格追加（append-only）**才能 98%+ 秒级命中缓存；
   - 因此不要在每轮动态改写 `req.system_prompt`，也不要在每轮反复用 `TextPart(...).mark_as_temp()` 事后删改上一轮用户消息里的注入块（事后删除会导致上一轮末尾 checkpoint 全部作废）；
   - 推荐做法（本整合包 `astrbot_plugin_endfield_news` 已内置）：对 `req.contexts` 中已出现过的记忆/心境/百科片段做**会话内增量去重**，仅首次或变化时以普通 `TextPart(...)` 追加到 `req.extra_user_content_parts` 末尾，既不重复塞入、又 100% 保持严格前缀追加以秒级复用缓存。
