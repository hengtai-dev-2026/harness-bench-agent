# dsh — harness-bench 通用 Headless Agent

符合 `harness-bench` 接入协议的通用 Agent，不含任何题库答案、不针对特定题目写死逻辑。

## 目录结构
```
agent/
  dsh.py                     主程序（Python 3 标准库，无第三方依赖）
  dist/dsh/dsh.exe           打包后的 Windows 可执行入口（推荐直接用这个）
  dist/dsh/skills/           随 exe 一并打包的通用技能文档与工具
  skills/
    classical-ciphers.md     古典密码/编码解题指南（按需 read_file 渐进披露）
    general-problem-solving.md
    crypto_solver.py         通用密码统计分析工具（bash 调用）
    quadgrams.txt.gz         英文四元组统计（通用语言模型）
  tests/
    make_dataset.py          合成古典密码 密文+问题+答案 数据集
    synthetic_ciphers.json   120 条本地合成测试数据
    eval_solver.py           本地密码分析准确率评测
    mock_server.py           本地模拟模型服务
    protocol_test.py         严格协议自测
```

## 使用方法
Runner 会自动传入 6 个参数，不需要手动指定 `--baseurl` / `--key`：

```powershell
# 方式 A：直接用绝对路径（推荐，最稳妥）
harness-bench run --data-id final2025-bench@v1 -- "C:\Users\huawei\WorkBuddy\2026-12-31-20-17-55\agent\dist\dsh\dsh.exe"

# 方式 B：把 dist\dsh 加入 PATH 后直接写 dsh
harness-bench run --data-id final2025-bench@v1 -- dsh

# 中断续跑 / 重新刷榜
harness-bench run --resume <run_id> -- "C:\...\dsh.exe"
harness-bench run --data-id final2025-bench@v1 --rerun -- "C:\...\dsh.exe"
```

首次运行会提示阅读检测说明并输入 `y`；也可在自动化前设置 `HARNESS_BENCH_ALLOW_INSPECTION=1`（不传给 Agent）。

## 设计要点（对应老师要求）
- **静态系统提示词**：不含时间、不含动态工具列表，`SKILLS` 路径每次运行固定 → 提高 KV 命中，避免账单起飞。
- **通用工具**：仅 `bash` / `write_file` / `read_file` / `fetch_url`；密码题靠 `bash + crypto_solver.py`（统计/暴力破解）而非硬编码答案。
- **渐进式披露**：技能文档按需 `read_file` 读取，不预加载进上下文。
- **极省模型调用**：允许一次响应批量输出多个 `<tool>` 块，工具结果一次性返回；通常 2 次模型调用即可完成一道密码题，避开 `429 model_limit`。
- **让 LLM 决定一切**：不加打断 LLM 请求的限时器；子进程 bash 有独立超时保护但不终止 Agent；遇到 429 时优雅降级输出已有最佳结果，而非 `exit 1` 导致预检失败。
- **严格协议**：`<hb_result>` 单组标记 + UTF-8 JSON（`answer`/`outputs`/`trace`）；`.jsonl` 轨迹 `seq` 从 0 连续、`turn` 从 1、`time` 毫秒、无数组/空行/多余字段；密钥全链路脱敏。
- **代理与证书**：继承 `HTTP_PROXY` / `HTTPS_PROXY` / `NO_PROXY` 与临时 CA（`SSL_CERT_FILE`、`REQUESTS_CA_BUNDLE`、`NODE_EXTRA_CA_CERTS` 等），模型调用与附件下载均走 Runner 代理。

## 本地自测（不触碰平台）
```powershell
python agent\tests\make_dataset.py
python agent\tests\eval_solver.py
python agent\tests\protocol_test.py
```

## 排错
- `output_error` / `trace 第 N 行 ...`：查看 Agent stderr 与本目录 `.dsh_trace.jsonl`。
- `429 model_limit`：减少单轮工具试错轮数（已尽量批量化），勿在 Agent 内加限时器。
- 附件下载失败：确认代理环境变量已传递给 Agent 子进程（默认继承）。
