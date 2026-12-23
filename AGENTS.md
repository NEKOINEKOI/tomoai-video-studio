# TOMOAI Video Studio · 本地操作

- 先确认当前目录及 Windows 环境，使用 Python 3.11 或 3.12。基础启动只用标准库。执行 python server.py --open。无需管理员权限。不要对外开放端口。
- 运行 python studio_cli.py tools 验证连接，再运行 python studio_cli.py drafts。CLI 按目录和版本寻找实例。如设置了 STUDIO_BASE，需先核对目标。
- 视频导出前检查 ffmpeg -version 和 ffprobe -version。模型、浏览器自动化均为可选，先让用户确认要启用的功能，不自动安装或启动外部模型。
- 用户要求填稿时按 README 的 apply 示例新建一期。更新前核对草稿 ID、要改的字段和用户在网页中的未保存编辑。用 get 验证结果。不要将正文、音色、笔记或密钥回传到其他服务。
- 删除、覆盖用户内容、付费调用、登录及对外发布前需单独确认。保留用户的 config.json、config.local.json、assets 和 data。只用 share.py 的白名单打包。
