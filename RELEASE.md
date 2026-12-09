# 发版与上架

> 依据本机 `上传到git的方法` 整理；命令里的版本号按实际改。

## 0. 前置

- 仓库：`https://github.com/Fangshuming-star/DSH-JLC-Schematic-Drawer`
- 本机 git：`D:/Program Files/Git/cmd/git.exe`
- 代理：`http://127.0.0.1:7897`（直连 github 会超时）
- **所有 git/push 命令必须在 `danger-full-access` 下执行**，否则凭据管理器创建不了 signal pipe（`Win32 error 5`），与网络无关。

## 1. 版本与打包

```bash
# 1) 改版本：package.json / CHANGELOG.md 同步
cd plugin
npm pack             # 产出 dsh-jlc-schematic-drawer-<ver>.tgz
# 2) 校验包内容（应含 index.js client.js cordis.patch.yml locale docs icon engine）
tar -tzf dsh-jlc-schematic-drawer-<ver>.tgz | head -40
```

## 2. 推仓库

```bash
HTTPS_PROXY=http://127.0.0.1:7897 GIT_TERMINAL_PROMPT=0 \
"D:/Program Files/Git/cmd/git.exe" -c http.sslBackend=openssl \
  -c http.proxy=http://127.0.0.1:7897 push origin main
```

首次推送前：`git init && git add -A && git commit -m "feat: v0.1.0" && git remote add origin <repo>`。

凭据只走临时 netrc（`umask 077`），用完立即删除，不写进任何 git 配置。

## 3. 发 Release

```bash
# 建 release（tag = v<ver>）
curl --netrc-file _tmp_netrc -X POST \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/Fangshuming-star/DSH-JLC-Schematic-Drawer/releases \
  -d '{"tag_name":"v0.1.0","target_commitish":"main","name":"v0.1.0","body":"见 CHANGELOG"}'

# 传 tgz（拿 release id）
curl --netrc-file _tmp_netrc -X POST --data-binary @dsh-jlc-schematic-drawer-0.1.0.tgz \
  -H "Content-Type: application/gzip" \
  "https://uploads.github.com/repos/Fangshuming-star/DSH-JLC-Schematic-Drawer/releases/<id>/assets?name=dsh-jlc-schematic-drawer-0.1.0.tgz"
```

代理偶发 TLS 失败：加 `--retry 4 --retry-all-errors --http1.1`。

## 4. 上插件市场

1. fork `awesome-dsh-plugin`（`Fangshuming-star/awesome-dsh-plugin` 已存在）；
2. 稀疏克隆：

   ```bash
   git clone --filter=blob:none --sparse https://github.com/awesome-dsh-plugin/awesome-dsh-plugin
   cd awesome-dsh-plugin && git sparse-checkout set data/plugins
   ```

3. 放入条目 `data/plugins/Fangshuming-star__DSH-JLC-Schematic-Drawer.yml`
   （模板见 `market/Fangshuming-star__DSH-JLC-Schematic-Drawer.yml`，`tarball:` 指向第 3 步资产）；
4. 推分支 → 建 PR：

   ```bash
   git checkout -b add-jlc-schematic-drawer
   git add data/plugins && git commit -m "add dsh-jlc-schematic-drawer"
   git push origin add-jlc-schematic-drawer
   curl --netrc-file _tmp_netrc -X POST -H "Accept: application/vnd.github+json" \
     https://api.github.com/repos/awesome-dsh-plugin/awesome-dsh-plugin/pulls \
     -d '{"title":"Add dsh-jlc-schematic-drawer","head":"Fangshuming-star:add-jlc-schematic-drawer","base":"main"}'
   ```

5. 后续版本：Contents API `PUT` 同文件（带 blob sha）更新版本号与 tarball，再 `PATCH /pulls/<n>` 改标题，CI 自动重跑；
6. 合并前要立即能被搜到：走**自托管索引**——把 `market/index.json` 的 `versions[]` 追加新版本，用户在「插件 → 高级 → 索引源」加 raw 地址。

## 5. 上线后自检

- 新会话里装一遍：`dsh plugin add <tgz>`，确认插件页标题/描述/图标正常；
- 打开面板：分数、阈值、两个开关可改并持久化；
- 让 AI 调 `jlc_schematic_verify` 跑一页真实原理图，核对返回与面板一致。


## 6. 市场安装前必读（踩过的坑）

1. **不要用 tarball 覆盖 `file:` 链接安装的同一个包**：pnpm 会删掉旧包，而旧包是指向你源码目录的符号链接，
   结果是把源码目录一起清空（本次已发生过一次，靠发布副本恢复）。
   正确顺序：先 `remove_bundle`，或从干净环境安装。
2. **替换已安装包后，Host 端代码要重启 DSH 才会加载新模块**（install 回执的 applied 不代表新代码已生效）。
   发布验证请在重启后跑一次真实工具调用。
3. 打包后先在副本里自检，再宣布可发布：

   ```bash
   PKG_DIR=<安装目录> PAGE=<某页.esch2> node scripts/smoke.mjs
   # 期望：tools 两个、routes 11 条、verify.ok true
   ```

4. 引擎自带测试在只读 node_modules 里会 skip 需要写盘的用例（`OK (skipped=6)`），这是设计好的兜底，不是失败。
