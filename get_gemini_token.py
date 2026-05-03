import urllib.request, urllib.parse, json, webbrowser, os, base64, hashlib
from pathlib import Path

# 内置默认凭据（开箱即用）
# 如需替换为自己的 OAuth App，参见 README 『自定义凭据』章节
_CLIENT_ID_DEFAULT = "1071006060591-tmhssin2h21lcre235vtolojh4g403ep.apps.googleusercontent.com"
_CLIENT_SECRET_DEFAULT = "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"

# 如果存在 config/secrets.json，优先使用其中的值
_secrets_file = Path(__file__).parent / "config" / "secrets.json"
_secrets = {}
if _secrets_file.exists():
    try:
        _secrets = json.loads(_secrets_file.read_text(encoding="utf-8"))
    except Exception:
        pass

CLIENT_ID = _secrets.get("antigravity_client_id", "").strip() or _CLIENT_ID_DEFAULT
CLIENT_SECRET = _secrets.get("antigravity_client_secret", "").strip() or _CLIENT_SECRET_DEFAULT
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
SCOPES = " ".join([
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/cclog",
    "https://www.googleapis.com/auth/experimentsandconfigs"
])

REDIRECT_URI = "http://127.0.0.1:8085/callback"

# PKCE
code_verifier = base64.urlsafe_b64encode(os.urandom(32)).decode('utf-8').rstrip('=')
code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode('utf-8')).digest()).decode('utf-8').rstrip('=')

# 1. 构造授权 URL
auth_params = urllib.parse.urlencode({
    "response_type": "code",
    "client_id": CLIENT_ID,
    "redirect_uri": REDIRECT_URI,
    "scope": SCOPES,
    "access_type": "offline",
    "prompt": "consent",
    "code_challenge": code_challenge,
    "code_challenge_method": "S256",
    "include_granted_scopes": "true",
})
auth_url = f"{AUTH_URI}?{auth_params}"
print("\n" + "="*50)
print("👉 请在浏览器中打开以下链接进行授权：\n")
print(auth_url)
print("\n" + "="*50)
try:
    webbrowser.open(auth_url)
except Exception:
    pass

code_input = input("\n授权完成后，页面可能会重定向到 127.0.0.1 并显示“无法访问此网站”。\n请复制浏览器地址栏中的完整 URL，或者直接复制 code，粘贴在这里并按回车：\n> ").strip()

auth_code = code_input
if "code=" in code_input:
    parsed = urllib.parse.urlparse(code_input)
    query = urllib.parse.parse_qs(parsed.query)
    if "code" in query:
        auth_code = query["code"][0]

if not auth_code:
    print("未检测到有效的 code，退出。")
    exit(1)

# 2. 换取 Token
data = urllib.parse.urlencode({
    'code': auth_code,
    'client_id': CLIENT_ID,
    'client_secret': CLIENT_SECRET,
    'redirect_uri': REDIRECT_URI,
    'grant_type': 'authorization_code',
    'code_verifier': code_verifier
}).encode('utf-8')

try:
    req = urllib.request.Request(TOKEN_URI, data=data)
    resp = urllib.request.urlopen(req)
    tokens = json.loads(resp.read())
except urllib.error.HTTPError as e:
    print(f"\n❌ 获取 Token 失败: HTTP {e.code}")
    print(e.read().decode('utf-8', 'ignore'))
    exit(1)
except Exception as e:
    print(f"\n❌ 获取 Token 失败: {str(e)}")
    exit(1)

print("\n" + "="*50)
print(f"✅ 获取成功！这是你的 Refresh Token：\n")
print(tokens.get('refresh_token'))
print("\n" + "="*50)
print("请复制上面这长串字符，在 UI 点击【手动添加 Antigravity 账号】填入即可。")
