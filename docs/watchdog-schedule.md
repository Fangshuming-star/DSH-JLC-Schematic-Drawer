# 看门狗定时任务（Windows 任务计划）

## 一次性注册（每 15 分钟）

```bat
schtasks /Create /TN "JLC-Watchdog" /SC MINUTE /MO 15 /TR "cmd /c C:\\path\\to\\tools\\watchdog.bat RevE >> C:\\path\\to\\watchdog.log 2>&1" /F
```

- 退出码 0 = 全部达标，可 `schtasks /Delete /TN "JLC-Watchdog" /F` 停掉；
- 退出码 1 = 还有未达标页，日志末尾就是可直接投给会话的提示词。

## DSH 定时任务（可选）

若用 DSH 自带调度，把提示词设为：

> 运行 `python tools/watchdog.py --match RevE`；退出码 1 则按输出继续修，退出码 0 则报告完成。

注意：定时任务会消耗额度，建议在验收阶段临时开启。
