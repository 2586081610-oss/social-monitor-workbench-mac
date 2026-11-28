# SocialMonitor 待办事项（TODO）

> 记录暂缓处理的非抖音平台与外围服务事项，当前主线优先保障**抖音端**稳定运行与每日 `14:40` 总结推送。

## 1. 暂缓平台恢复与联调
- [ ] **B站（`谭成义（B站）`） & Twitter（`天策 @Leobai825`）**：
  - 现状：因本机 `127.0.0.1:1200` RSSHub 未运行，持续报 `[Errno 61] Connection refused`。
  - 待办：确认是否保留这两个信源；若保留，排查 `./start_rsshub.sh` 启动与稳定性（含代理/风控配置）。
- [ ] **小红书（`长宁辛吉德`）**：
  - 现状：`TMPDIR` 继承失效路径的根因已随 `tools/mac_runtime.sh` 与 `monitor/main.py` 一并修复。
  - 待办：后续单独验收 `xhs_fetch_notes.py` 在重启后的实际抓取成功率与 Cookie 有效性。
