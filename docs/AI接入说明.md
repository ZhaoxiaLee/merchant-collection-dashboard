# 本地接入

在项目目录运行 `.venv/bin/python -m pip install -r requirements.txt`。双击「配置DeepSeek.command」隐藏输入密钥，或在启动环境设置 DEEPSEEK_API_KEY。环境变量优先于本地 .env，模型变量为 DEEPSEEK_MODEL，默认 deepseek-flash。双击「启动收缴管理.command」，进入 AI 智能分析，手动测试连接。测试只发送固定 JSON 请求。

服务启动时执行 schema.sql 中的增量建表。分析记录保存在原库，包含业务快照、原始跟进文本、结果、版本、模型与用量。请限制数据库和 .env 的访问权限。日志只记录调用时间、模型、用量。

GET /api/ai/status 和 /api/ai/history 读取配置和记录。POST /api/ai/test 测试连接。POST /api/ai/analyze 使用 history 返回的 fingerprint。arrears、strategy、report 另需 mode（masked 或 original）和 authorized=true。POST /api/ai/preview 接受 fingerprint、kind、mode，返回本地预览。

运行 `.venv/bin/python -m unittest discover`，原有 HTTP 测试需允许本机回环端口。
