import sys
import json
from scripts.service import CodexService

def main():
    service = CodexService()
    accounts = service.get_accounts()
    
    # fetch for 'gg'
    alias = 'gg'
    if alias not in accounts:
        return
        
    auth_payload, _ = service._load_account_auth(alias)
    tokens = auth_payload.get("tokens", {})
    access_token = tokens.get("access_token")
    project_id = tokens.get("project_id") or tokens.get("managed_project_id") or service.ANTIGRAVITY_FALLBACK_PROJECT_ID
    
    refresh_token = tokens.get("refresh_token")
    if refresh_token:
        try:
            new_tokens = service.refresh_antigravity_token(refresh_token)
            access_token = new_tokens.get("access_token", access_token)
        except Exception:
            pass

    payload, headers, raw = service._request_with_headers(
        service.ANTIGRAVITY_FETCH_MODELS_URL,
        method="POST",
        headers=service._antigravity_headers(access_token),
        json_body={"project": project_id},
    )
    
    models = payload.get("models", {})
    for name, info in models.items():
        group = CodexService._antigravity_group_name(name)
        if group == "Gemini Pro":
            quota = info.get("quotaInfo", {})
            print(f"{name}: remaining={quota.get('remainingFraction')}, reset={quota.get('resetTime')}")

if __name__ == "__main__":
    main()
