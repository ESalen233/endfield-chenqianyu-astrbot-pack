# 身份称呼适配说明（从「大肥鱼」套件切换为「陈千语」时必看）

## 为什么切了陈千语人设卡，她还是喊我“主人”？

如果你是在「大肥鱼（dafeiyu-astrbot）」整合包的基础上导入陈千语人设卡，以下两个自带插件会默认把“主人”标签注入给模型：

1. **`astrbot_plugin_face_convert/main.py`**：会在管理员发出的每条消息前硬编码拼接 `[主人(你的QQ号)]`。
2. **`astrbot_plugin_affective_core/main.py` & `dynamics.py`**：心境中枢生成的情绪备忘录里默认写着“主人正在处理正经问题……”“像窝在岸边打哈欠”等大肥鱼专属描述。

## 推荐改法（人格自适应，保留两套人设随时切换）

### 1. 适配 `astrbot_plugin_face_convert/main.py`
在给管理员消息拼接前置标签的位置，先读取当前默认人格 `persona_id`：
- 当人格为 `大肥鱼` 时，继续使用 `[主人(sid)]`；
- 当人格为 `陈千语`（或其他终末地角色）时，自动改用 **`[管理员(sid)]`**。

### 2. 适配 `astrbot_plugin_affective_core/main.py` & `dynamics.py`
- 在 `dynamics.py` 的 `_TAG_PREFIX_RE` 正则里同时兼容 `主人` 与 `管理员` 前缀。
- 在 `main.py` 注入 `memo` / `bg_memo` 前做人格判断：
  ```python
  sys_p = req.system_prompt or ""
  if "大肥鱼" not in sys_p and ("陈千语" in sys_p or "管理员" in sys_p):
      memo = memo.replace("主人", "管理员").replace("像窝在岸边打哈欠", "略带疲惫想歇会儿")
  ```

### 3. 切换人格后记得发 `/reset`
旧的群聊或私聊历史里可能攒着几十条旧人格的“肥鱼/主人”回复，受大模型上下文模仿惯性影响很容易串台。切换人格后在对应窗口发一句 **`/reset`** 清空当场短期上下文即可立刻生效（不会清除长期记忆库）。
