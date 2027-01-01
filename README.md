# 《明日方舟：终末地》陈千语 AstrBot 人设卡 & 全量知识库整合包（v2.0 周年版）

> 一套专为 **AstrBot（v4.x）+ 本地/云端大模型** 深度调优的《明日方舟：终末地》**「陈千语」角色人设卡 + 截至 2.0「苍白的终结者」一周年全量六卷 RAG 百科与第一人称人际印象库 + 官号同步与防漂移配套插件**。

- **适用平台**：QQ（NapCat / OneBot）、AstrBot WebChat 及其他 AstrBot 接入平台
- **知识库时效**：已同步至 **2026 年 12 月 29 日一周年庆典暨 2.0 全面革新版本「苍白的终结者」**（含 2027 年 1 月 7 日上线信息、38 位可游玩干员、核心 NPC、全社区外号与基建黑话）
- **实测环境**：AstrBot v4.30.5 + 本地 Strata Qwen4-35B-A3B (`UD-IQ4_XS`) + 本地 CPU 向量服务 (`BAAI/bge-small-zh-v1.5`，0 显存占用)

---

## 核心特性一览

1. **高还原度「陈千语」人设卡（[persona/](persona/)）**
   - 完整覆盖宏山陈氏出身、龙族少女双马尾服设、乐天武痴性格、直率靠谱外勤搭档口吻，以及与管理员/佩丽卡/诀（李织烟）/狼卫/汤汤/武陵老乡的关系定位。
   - 内置**第一人称当事人口吻与主观评人原则**：聊起塔卫二同伴、老乡、前辈或对手时，默认先说明“我和对方的关系”并给出带温度的陈千语式主观评价（拒绝冷冰冰的百科播报腔），仅在明确问游戏职业/星级/专武/机制/卡池时补充客观设定。
   - 内置**称呼铁律**（只称呼已确认身份的管理员为“管理员”，绝不喊错“主人”）。
   - 内置**纯中文与纯文本铁律**（杜绝 QQ 无法渲染的 `**` 粗体、`###` 标题与低量化模型易发的中英混杂漂移）。
   - 内置**工具协作分工协议**（查设定/外号走本地知识库，查最新动态/日历原图走官号情报工具）。
2. **截至 2.0 的六卷 RAG 精校知识库（[knowledge_base/](knowledge_base/)）**
   - 全部按 Markdown 标题层级切块设计（单卡片均控制在 440 字以内，完美适配 `chunk_size=480` 单块不截断），经过 BWiki、萌娘百科与 2.0 官方高清原图多源交叉核查。
   - **卷一**：塔卫二世界观、历史纪年、协议源石/AIC/侵蚀/息壤/再旅者、十大核心势力、四号谷地/武陵/雪松林/白垩洲（Gypsosia）与罗德岛陆行舰。
   - **卷二**：终末地工业（12 位）+ 罗德岛（8 位，含 2.0 实装 6 星**华法琳**），共 20 位干员完整档案与外号。
   - **卷三**：宏山/环塔/工团/铁誓/塞什卡/寂语/众生/白垩洲（18 位，含 2.0 下半 6 星电磁手铳先锋**南契**）与核心 NPC（**阿达希尔**、**聂菲斯**、**M3 / Mon3tr**、马丁、安德烈等）。
   - **卷四**：第一/二章主线全脉络、1.0～2.0「苍白的终结者」完整版本编年史（含 `ENDFIELDV2` 兑换码、卡池排期、破碎协议与周年福利）、物理/法术/失衡战斗机制与黑话。
   - **卷五**：高密度《全角色外号别称与社区黑话速查表》（覆盖 `42姐 / ff0 / M3 / 小羊 / 洁哥 / 钓鱼佬 / 大葱姐 / 祀宝 / 战争王庭公主 / 牢广 / 踩锅侠 / 扫福瑞 / 前夫哥 / 男鬼 / 猫头鹰 / 兔头 / 紫药` 等全网高频黑话）。
   - **卷六（新增）**：《陈千语视角人际关系与主观印象录》（一次性覆盖全部 **38 位可游玩干员 + 全部核心 NPC 与家人**，共 45 张纯中文第一人称印象卡，按亲疏分三档，零场外星级/数值词，配合插件意图分流彻底告别“维基百科腔”，且切回大肥鱼等其他人格时自动隔离防串台）。
3. **满速 KV 缓存友好的混合检索方案 + 配套插件（[plugins/](plugins/) & [tools_and_patches/](tools_and_patches/)）**
   - 推荐开启 `kb_agentic_mode: true` + 配套插件中的**终末地关键词 15ms 按需预取**：日常闲聊完全不注入临时文本，保持本地推理引擎 **99.3% KV 缓存命中（0.5～1.2s 秒回）**；一旦提及终末地角色、外号或 2.0 情报，自动在 15ms 内精准注入去 `**` 纯中文资料。
   - 配合 `kb_dense_weight: 0.50`（50% 语义向量 + 50% BM25 精确词法匹配），高频外号检索命中率从 `72%` 提升至 **`100% (18/18)`**。
   - 内置 **QQ / WebChat 双通道确定性去 `**` / `###` 清洗器**（保留代码块与链接），确保 QQ 端绝不再吐星号。
   - 内置 **QQ 群聊底层报错静默拦截**（拦截 `409 Conflict` / `Error occurred during AI execution` 等原始报错外泄到群聊，同时保留私聊/WebChat 排障信息）与 **同轮工具循环重复回复去重**（拦截模型反复伴随工具调用吐出的高度雷同刷屏消息）。
   - 附带 **零显存本地 CPU 向量服务**（`local_embedding_server.py`，关闭 ONNX 无限增长内存池，稳占 ~150MB 内存、0MB 显存）及 **LivingMemory 长期记忆全中文化与单轮防重补丁**（含内置 `.txt` 模板修复、单轮记忆幂等锁与 KV 缓存防失效指南）。

---

## 实测效果展示（AstrBot 实机截图）

### 1. 人设报到口吻 & 多外号/NPC 精准考据
> 实测同时询问 `42姐`、`ff0`、`钓鱼佬`、`牢广` 及 `阿达希尔` 种族：单次调用本地知识库，全中文纯文本、零 `**` 粗体、0 幻觉一次答全（连阿达希尔“斐迪亚超域重塑异化常被误认作萨卡兹”也精准命中）。

![陈千语人设报到与高频外号精准识别](screenshots/01_webchat_persona_and_nicknames.png)

### 2. 2.0「苍白的终结者」一周年最新情报划重点
> 实时同步 2026-12-29 一周年直播情报，准确总结 1 月 7 日上线、白垩洲/源石弧、华法琳（赤红道标）与南契（惊雷）卡池、庄方宜复刻、兑换码 `ENDFIELDV2`、累计 18,500 嵌晶玉与免费自选 6 星干员/武器福利。

![2.0苍白的终结者一周年最新情报总结](screenshots/02_webchat_v2_anniversary_news.png)

### 3. AstrBot 知识库索引概览 & 陈千语人设卡
> 共索引 **5 篇文档 / 107 个保留标题层级的语义块**，运行在本地零显存 CPU 向量模型 `local_bge_a1` 上。

| 知识库索引状态（5 卷 / 107 块） | 人格设定页（「陈千语」卡片） |
| :---: | :---: |
| ![终末地百科全书索引状态](screenshots/03_knowledge_base_overview.png) | ![陈千语人格设定卡片](screenshots/04_persona_card.png) |

---

## 实测性能基准（本地 RTX 5070 Ti + Strata Qwen4-35B-A3B）

| 指标 | 实测结果 | 说明 |
| :--- | :--- | :--- |
| 本地 BGE 检索耗时 | **14.7～16.6 ms** | 纯 CPU ONNX，0 MiB 显存，不影响本地工作模型显存 |
| 日常连续闲聊速度（T2 / T3） | **0.73～1.33 秒**（首字 0.51～0.67s） | 按需检索模式下 Strata KV Cache **99.3% 命中**（自动注入模式每轮全量重算约 5.5s） |
| 18 个高频外号检索命中率 | **18 / 18（100%）** | `kb_dense_weight=0.50` 相比默认 `0.75`（13/18）大幅提升生僻外号召回 |
| QQ 输出 `**` 星号残留率 | **0%** | 人设硬规则 + `on_llm_response` & `on_decorating_result` 双层清洗 |

---

## 目录结构

```text
endfield-chenqianyu-astrbot-pack/
├── README.md                                  # 项目说明与完整使用文档
├── LICENSE                                    # MIT 开源许可（含游戏版权声明）
├── persona/
│   ├── 陈千语-system-prompt.txt               # 陈千语完整人设系统提示词（可直接粘贴）
│   └── 陈千语-astrbot-persona.json            # AstrBot 标准人设 JSON 文件
├── knowledge_base/
│   ├── 01_世界观与各大势力设定.md              # 卷一：世界观、概念、十大势力与白垩洲
│   ├── 02_全干员完整档案_上_终末地与罗德岛.md   # 卷二：20位干员（含2.0华法琳）与外号
│   ├── 03_全干员完整档案_下_各大阵营与核心NPC.md # 卷三：18位干员（含2.0南契）+阿达希尔/M3等NPC
│   ├── 04_主线剧情_全版本编年史与机制黑话.md    # 卷四：主线脉络、1.0-2.0编年史与战斗机制
│   ├── 05_全角色外号别称与社区黑话速查表.md     # 卷五：全角色高频外号、本家代称与基建黑话
│   ├── 06_陈千语视角人际关系与主观印象录.md     # 卷六：全38干员+核心NPC第一人称关系与主观印象（45卡）
│   └── kb_recommended_config.json             # 推荐分块与混合检索配置参考
├── plugins/
│   └── astrbot_plugin_endfield_news/          # 终末地官号同步 + 15ms外号预取 + QQ去**清洗插件
│       ├── metadata.yaml
│       ├── main.py
│       └── syncer.py
├── tools_and_patches/
│   ├── local_embedding_server.py              # 零显存本地 CPU BGE-small-zh-v1.5 嵌入服务
│   ├── livingmemory_zh_patch.md               # LivingMemory 长期记忆模板全中文化补丁指南
│   └── identity_tag_adaptation.md             # 称呼适配指南（从“主人”切换为“管理员”）
├── scripts/
│   └── import_to_astrbot.py                   # 一键自动导入人设+知识库+推荐检索参数脚本
└── screenshots/                               # AstrBot 实机对话与后台展示截图（4张）
```

---

## 快速上手（两种安装方式）

### 方式一：一键脚本自动导入（推荐）

前置条件：AstrBot 已运行且已配置好至少一个 **Embedding（嵌入模型）提供商**（例如 `local_bge_a1` 或硅基流动 `BAAI/bge-m3`）。

```bash
# 1. 安装依赖（如环境已有 requests 可跳过）
pip install requests

# 2. 运行一键导入脚本（将密码与嵌入模型 ID 替换为你的实际配置）
python scripts/import_to_astrbot.py \
  --base-url http://127.0.0.1:6185 \
  --username astrbot \
  --password 你的AstrBot管理密码 \
  --embedding-id local_bge_a1 \
  --activate-persona
```

脚本会自动完成：
1. 创建或更新 `陈千语` 人设卡（加 `--activate-persona` 可同时设为默认人格）；
2. 创建 `终末地百科全书` 知识库并按 `chunk_size=480`、`chunk_overlap=60` 上传索引全部 6 卷文档（约 154 个语义块）；
3. 自动将 `kb_names=["终末地百科全书"]`、`kb_agentic_mode=true`、`kb_dense_weight=0.50`、`kb_final_top_k=5` 热写入 AstrBot 配置。

### 方式二：AstrBot 管理页手动导入

1. **导入人设卡**：打开 AstrBot 后台 → **人格设定** → **创建人格**，名称填 `陈千语`，将 [persona/陈千语-system-prompt.txt](persona/陈千语-system-prompt.txt) 全文粘贴进系统提示词，并在配置中设为默认人格。
2. **创建知识库**：打开 **知识库** → 新建知识库，名称填 `终末地百科全书`，选择你的中文 Embedding 模型，分块参数建议：
   - 分块大小（`chunk_size`）：`480`
   - 重叠长度（`chunk_overlap`）：`60`
3. **上传六卷文档**：将 [knowledge_base/](knowledge_base/) 下的 `01`～`06` 六个 `.md` 文件批量上传并等待索引完成（约 154 个语义块）。
4. **配置检索参数**：在 AstrBot **配置文件** 中绑定知识库：
   - `kb_names`: `["终末地百科全书"]`
   - `kb_agentic_mode`: `true`（强烈推荐，保护本地推理引擎 KV 缓存，日常对话不掉速）
   - `kb_dense_weight`: `0.50`（50% 语义 + 50% BM25 词法，确保冷门外号 100% 命中）
   - `kb_final_top_k`: `5`

---

## 进阶配套组件（强烈推荐搭配）

### 1. 安装终末地官号同步 & 防星号/外号预取插件
将 `plugins/astrbot_plugin_endfield_news/` 整个目录复制到 `AstrBot/data/plugins/` 下并在后台重载插件即可获得：
- **启动自动 + 每 24 小时同步**：自动抓取 B 站官号 `@明日方舟终末地`、官网公告与版本日历纯图（支持群聊发完日历原图后静默不刷屏、管理员私聊保留总结）；
- **15ms 终末地外号/专词按需预取**：仅当用户提到终末地相关词条或外号时触发，日常闲聊零开销；
- **QQ / WebChat 双通道去 `**` 清洗器**：自动去掉模型偶尔漏出的 `**` 与 `###`（跳过代码块与 URL）；
- **QQ 群聊防报错外泄 & 同轮重复消息去重**：静默拦截发往群聊的模型/引擎原始错误（私聊与 WebChat 仍正常显示以便排障），并自动合并/拦截单轮工具循环内相似度 ≥ 72% 的重复纯文本回复；
- **管理指令**：`/更新终末地`、`/终末地状态`、`/存终末地 [标题]`。
- 可选环境变量（不填则自动使用插件数据目录）：
  - `ENDFIELD_KB_DIR`：官号动态与原图缓存目录
  - `ENDFIELD_BILI_COOKIE_FILE`：可选 B 站 Netscape 格式 Cookie 文件（提高 B 站动态抓取稳定性）
  - `ENDFIELD_VISION_API_BASE`：可选本地多模态视觉模型 OpenAI 接口地址（默认 `http://127.0.0.1:47831/v1`）
  - `ENDFIELD_VISION_API_KEY`：视觉接口 API Key（可选）

### 2. 零显存本地 CPU 向量服务（可选）
如果你在本地跑大语言模型、不想让 Embedding 模型抢占显存，可直接运行 [tools_and_patches/local_embedding_server.py](tools_and_patches/local_embedding_server.py)：
```bash
pip install fastapi uvicorn onnxruntime tokenizers huggingface-hub numpy
python tools_and_patches/local_embedding_server.py
```
然后在 AstrBot **模型提供商 → 新增 Embedding** 中填写：
- Base URL：`http://127.0.0.1:18100/v1`
- Model：`BAAI/bge-small-zh-v1.5`
- 向量维度：`512`

### 3. 长期记忆中文化 & 称呼适配补丁
- 若同时使用 `astrbot_plugin_livingmemory` 且发现本地低量化模型私聊时容易夹杂 `just / seat` 等英文词，请按 [tools_and_patches/livingmemory_zh_patch.md](tools_and_patches/livingmemory_zh_patch.md) 将记忆注入头尾改为纯中文。
- 若你是从「大肥鱼」套件切换而来、发现陈千语仍称呼你为“主人”，请参考 [tools_and_patches/identity_tag_adaptation.md](tools_and_patches/identity_tag_adaptation.md)。

---

## 常见问题（FAQ）

- **Q：切换为「陈千语」后，为什么在旧 QQ 群里她偶尔还是会带出之前人格的自称？**
  - A：这是因为旧群聊上下文里积压了几十条旧人格的发言记录，大模型受上下文惯性影响会滑回旧口癖。在对应群聊或私聊里发送一句 **`/reset`** 清空当场短期上下文即可立即恢复纯正陈千语口吻（不会删除长期记忆库中的记录）。
- **Q：如何继续扩充新版本或群里的私房外号？**
  - A：直接编辑 `knowledge_base/05_全角色外号别称与社区黑话速查表.md`，在 AstrBot 知识库后台删旧传新即可秒级热生效。

---

## 免责声明与许可

- 本仓库中的脚本、插件代码与工具采用 **MIT License** 开源。
- 《明日方舟：终末地》相关角色名称、世界观设定与官方素材版权均归 **上海鹰角网络科技有限公司（Hypergryph）** 所有，本项目仅为玩家社区非商业化同人/学习交流整理。
