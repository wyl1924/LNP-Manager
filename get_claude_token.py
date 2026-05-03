import urllib.request, urllib.parse, json, webbrowser, os, base64, hashlib
from pathlib import Path

# 内置默认凭据（开箱即用）
# 如需替换为自己的 OAuth App，参见 README 『自定义凭据』章节
_CLIENT_ID_DEFAULT = "9d1c250a-e61b-44d9-88ed-5944d1962f5e"

# 如果存在 config/secrets.json，优先使用其中的值
_secrets_file = Path(__file__).parent / "config" / "secrets.json"
_secrets = {}
if _secrets_file.exists():
    try:
        _secrets = json.loads(_secrets_file.read_text(encoding="utf-8"))
    except Exception:
        pass

CLIENT_ID = _secrets.get("claude_client_id", "").strip() or _CLIENT_ID_DEFAULT
AUTH_URI = "https://claude.ai/oauth/authorize"
TOKEN_URI = "https://platform.claude.com/v1/oauth/token"
SCOPES = "org:create_api_key user:profile user:inference user:sessions:claude_code user:mcp_servers user:file_upload"
REDIRECT_URI = "https://platform.claude.com/oauth/code/callback"

# PKCE
code_verifier = base64.urlsafe_b64encode(os.urandom(32)).decode('utf-8').rstrip('=')
code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode('utf-8')).digest()).decode('utf-8').rstrip('=')

# 1. 构造授权 URL
encoded_redirect_uri = urllib.parse.quote(REDIRECT_URI, safe='')
encoded_scope = urllib.parse.quote(SCOPES, safe='').replace("%20", "+")

auth_url = f"{AUTH_URI}?code=true&client_id={CLIENT_ID}&response_type=code&redirect_uri={encoded_redirect_uri}&scope={encoded_scope}&code_challenge={code_challenge}&code_challenge_method=S256&state=claude"

print("\n" + "="*50)
print("👉 请在浏览器中打开以下链接进行授权：\n")
print(auth_url)
print("\n" + "="*50)
try:
    webbrowser.open(auth_url)
except Exception:
    pass

code_input = input("\n授权完成后，页面会重定向到 claude.com 的回调地址并可能显示内容。\n请复制浏览器地址栏中的完整 URL，或者直接复制 code，粘贴在这里并按回车：\n> ").strip()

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
    'redirect_uri': REDIRECT_URI,
    'grant_type': 'authorization_code',
    'code_verifier': code_verifier
}).encode('utf-8')

try:
    req = urllib.request.Request(TOKEN_URI, data=data)
    # Claude token endpoint may require specific headers
    req.add_header('User-Agent', 'codex-dock/1.0')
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
print(tokens.get('refresh_token', '未返回 refresh_token（可能在此流程中直接返回 access_token）'))
if 'access_token' in tokens:
    print("\n这是你的 Access Token：")
    print(tokens.get('access_token'))
print("\n" + "="*50)
print("请复制上面这长串字符，在 UI 点击【手动添加账号】填入即可。")
