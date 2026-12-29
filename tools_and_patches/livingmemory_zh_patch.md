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

### 2. 同步修改 `AstrBot/data/plugins/astrbot_plugin_livingmemory/core/prompts/prompt_manager.py`

找到 `memory_injection_header` 与 `memory_injection_footer` 的 `"default"` 字段，同步替换为上面两段纯中文文本。

### 3. 重载插件

在 AstrBot 后台 **插件 → `astrbot_plugin_livingmemory` → 重载** 即可热生效。配合陈千语人设卡中的“纯中文与纯文本铁律”，私聊英文漂移可降至 0%。
