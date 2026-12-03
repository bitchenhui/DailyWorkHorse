# 亲身经历素材库（experiences.md）

> 这是「爆点脚本图文」管线（`xhs_script`）的内容之根：大模型从中选 0–1 条
> 真实经历与当天 AI 热点组合成一期脚本。下面先保留了两个 `status: 示例`
> 占位条目（加载时跳过，仅作格式示范），之后是主人按原话整理的真实条目——
> 标着「待补」「待主人补」的字段主人会自己补，程序按原文读取、不挑内容。
> 禁区里写着「不编造自己没经历过的故事」，素材库空着时管线会只用热点、
> 不虚构经历。
>
> 格式：每个条目一个 `## ` 小节，下面是 `key: value` 行。字段：
> `id`（唯一标识，模型会引用它）、`日期`、`场景`、`做了什么`、`结果`、
> `教训或结论`、`截图`（相对仓库的图片路径，放在 `assets/screenshots/`，
> 没有就留空）、`标签`（逗号分隔）、`status`（`ok` 才会被采用）。

## 用 Claude 重构了转码脚本

id: claude-transcode
日期: 2026-11-12
场景: 周末在家想把一批旧 H.264 素材批量转 AV1
做了什么: 让 Claude 写了条 ffmpeg 批处理脚本，跑了 2000 多个文件
结果: 42% 的文件转码失败，错误全在循环里的一个 shell 引号
教训或结论: agent 生成的脚本要先拿 10 个文件试跑，再放全量
截图:
标签: AI编程, ffmpeg, 踩坑
status: 示例

## 拿 vLLM 部署了个小模型服务

id: vllm-local
日期: 2026-11-20
场景: 公司内网想给团队搭个不外传的问答服务
做了什么: 用 vLLM 起 7B 模型，压测到 200 QPS
结果: 单卡 A10 勉强 80 QPS，长请求排队把短请求全堵死
教训或结论: 没做请求分级前别吹「能用」，先量化再说
截图:
标签: vLLM, 部署, 性能
status: 示例
## 从 Cursor 订阅起步：SSH 远程开发最顺

id: cursor-ssh-vscode
日期: 待补
场景: 算法工程师日常在远程服务器上改代码、跑实验，一直用 VSCode 系的编辑器
做了什么: 订阅 Cursor，用它的 AI 补全和对话做日常开发，主要在 SSH 远程环境下
结果: 体验生态最贴近 VSCode，对 SSH 环境兼容很好；但订阅太贵，而且始终是插件形态
教训或结论: 远程开发先把 SSH 兼容性放第一位；插件形态的 AI 有天花板，贵到一定程度就会想换（黄蓉归纳，待主人确认）
截图:
标签: Cursor, AI编程, 远程开发, SSH
status: ok

## Claude Code + CC Switch：公司订阅和个人 MiniMax 年度订阅都用起来

id: claude-code-ccswitch
日期: 待补
场景: 想用 Claude Code 的 agent 体验，手里有好几家供应商的订阅（公司订阅 + 个人买的 MiniMax 年度订阅）
做了什么: 用 Claude Code + CC Switch 组合，把多家供应商的 key 切换着在 Claude Code 里用
结果: 这时候大概体验到了 agent 的优势，开始在自己的工作流里尝试结合 agent 做提效、自动化和 autoloop
教训或结论: agent 的体验和具体哪家模型可以解耦——一个入口（Claude Code）+ 一个切换器（CC Switch）就能把手里的订阅全用上（黄蓉归纳，待主人确认）
截图:
标签: Claude Code, CC Switch, MiniMax, agent
status: ok

## 把 agent 塞进日常工作流：提效、自动化、autoloop

id: agent-autoloop-workflow
日期: 待补
场景: 体验到 agent 的优势后，想把算法工程师的日常工作流交给 agent 一部分
做了什么: 在自己的工作流里结合 agent 做提效、自动化和 autoloop 的实现
结果: 有一些效果还不错（具体案例待主人补）
教训或结论: 待主人补
截图:
标签: agent, 自动化, autoloop, 工作流, 算法工程师
status: ok

## 国产 agent 组合试一遍：DeepSeek、GLM + zcode

id: glm-zcode-domestic
日期: 待补
场景: 想试国产模型 + 国产 agent harness 的组合
做了什么: 试了 DeepSeek、GLM；个人买了 GLM 年度 Pro Coding Plan；在 zcode 里做了很多尝试
结果: zcode 基本上是纯国产化的 agent，重置卡和赠送额度做得挺好，体验也很稳定
教训或结论: 国产 agent 的额度机制（重置卡、赠送额度）是实际的体验加分项（黄蓉归纳，待主人确认）
截图:
标签: GLM, 智谱, DeepSeek, zcode, 国产模型, coding plan
status: ok

## 因为模型强度回到 Codex Pro

id: codex-pro-return
日期: 待补
场景: 国产组合用了一阵之后，还是因为模型强度的原因
做了什么: 续了 Codex 200 美元的 Pro 套餐
结果: 体验到世界顶级的模型后就再也回不去了
教训或结论: 额度和价格决定「日常用谁」，模型强度决定「难活给谁」（黄蓉归纳，待主人确认）
截图:
标签: Codex, OpenAI, 模型强度, coding plan
status: ok

## 黑五入手 Google AI Pro，想体验 carbon

id: google-ai-pro-carbon
日期: 待补（黑五）
场景: 已经有很多 coding plan 了，还是想体验 Google 的能力
做了什么: 黑五买了 Google AI Pro 套餐，想体验 carbon 的能力
结果: 待主人补
教训或结论: 待主人补
截图:
标签: Google AI Pro, carbon, 黑五
status: ok

## 个人助理 bot 横评：Grok bot、dots，最后留在 Orca

id: orca-multi-agent-orchestration
日期: 待补
场景: 手里 coding plan 越来越多，问题变成「怎么充分发挥每一个 agent 和模型的能力来完成算法优化和工作流设计」；之前用过几个个人助理 bot（Grok bot、dots）
做了什么: 开始接触 Orca，用 Orca + CC Switch 把所有模型和 agent 能力编排到一起
结果: Grok bot、dots 的体验都没有 Orca 的 bots 好用；Orca 的工作流编排天生适合多 agent 和多模型的使用；Orca + CC Switch 可以把所有模型和 agent 能力都用到，还完美支持手机远程
教训或结论: 多 agent 的关键不是再多一个模型，而是有一个能把它们编排起来的调度层
截图: assets/screenshots/orca.png
标签: Orca, 多agent, 编排, Grok bot, dots, 手机远程
status: ok
