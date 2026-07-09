"""获取当前 ngrok 公网 URL，用于更新飞书回调地址。"""
import json
import urllib.request

try:
    req = urllib.request.Request("http://localhost:4040/api/tunnels")
    with urllib.request.urlopen(req, timeout=5) as resp:
        data = json.loads(resp.read())
        for tunnel in data.get("tunnels", []):
            public_url = tunnel.get("public_url", "")
            if public_url.startswith("https"):
                print(f"ngrok 公网 URL: {public_url}")
                print(f"飞书回调地址: {public_url}/api/feishu/webhook")
                break
        else:
            print("未找到 ngrok 隧道，请确认 ngrok 已启动: docker compose up -d ngrok")
            print("或访问 http://localhost:4040 查看状态")
except Exception as e:
    print(f"无法连接 ngrok (http://localhost:4040): {e}")
    print("请确认 ngrok 已启动: docker compose up -d ngrok")
