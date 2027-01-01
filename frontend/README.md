# CiteTask 前端

Vue 3、TypeScript 和 Vite 实现工作区。[临时预览](../README.md#快速开始)会同时启动 API 和前端。登录页和工作区右上角都可切换深浅主题。

[![登录工作区，右上角可切换主题](../docs/showcase/login.png)](../docs/showcase/login.png)

## 界面与操作

- [登录与注册](../docs/showcase/register-mobile.png)后，桌面端通过侧栏切换面板，手机端使用[底部导航](../docs/showcase/README.md#手机端)。桌面按 `Ctrl + K` 查找资料。
- [智能问答](../docs/智能问答界面与验收.md)支持指定资料、继续追问和查看原文。按 `Ctrl + Enter` 提交，单按 Enter 换行。换话题时点「新问题」。
- [新增资料](../docs/showcase/add.png)支持 DOCX、Markdown、文字版 PDF 和 TXT。浏览器提取文字，保存时只提交标题和正文。[导入限制](../docs/开发与历轮验证索引.md#从文件新增资料)
- [我的任务](../docs/问答引用与任务联动验收.md)可从引用建任务或给已有任务追加原文。[回答偏好](../docs/回答偏好界面与验收.md)管理快捷设置和自定义记忆。

## 本地开发

先按[部署文档](../docs/数据库初始化与部署验收.md)启动本机后端。在 `frontend` 目录运行以下命令。

~~~powershell
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
~~~

默认将 `/api` 转发至 `127.0.0.1:5000`。需要浏览器直连 Flask 时，按[独立联调说明](../docs/前后端独立启动与联调.md)配置开发来源和 `VITE_API_ORIGIN`。临时演示脚本自动指定本轮 Flask 端口，使用独立的开发缓存。

运行 `npm.cmd run build` 会先执行 vue-tsc，再构建到 `dist`。部署时保留整个目录，包括 PDF.js 的字体、字符映射、许可证和工作线程。构建产物使用同源的 `/api`。

[浏览器用例](tests)中的部分脚本会修改资料、任务或偏好。请使用脚本对应的全新临时实例，先核对初始数据和页面控件，再按[演示步骤](../docs/showcase/README.md)复查。
