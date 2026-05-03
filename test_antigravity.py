#!/usr/bin/env python3
"""
测试 Antigravity 账号管理功能
"""

from scripts.service import CodexService

def test_antigravity_integration():
    """测试 Antigravity 集成"""
    service = CodexService()
    
    print("=" * 60)
    print("测试 Antigravity 账号管理功能")
    print("=" * 60)
    
    # 1. 测试添加 Antigravity 账号
    print("\n1. 测试添加 Antigravity 账号...")
    try:
        # 注意：这里使用测试数据，实际使用时需要真实的 refresh_token
        result = service.add_antigravity_account(
            alias="test-google",
            email="test@gmail.com",
            refresh_token="test_refresh_token_placeholder",
            project_id="test-project-123"
        )
        print(f"   ✓ 添加成功: {result}")
    except Exception as e:
        print(f"   ✗ 添加失败: {e}")
    
    # 2. 测试获取账号类型
    print("\n2. 测试获取账号类型...")
    accounts = service.get_accounts()
    for alias in accounts.keys():
        account_type = service.get_account_type(alias)
        print(f"   - {alias}: {account_type}")
    
    # 3. 测试按类型分组
    print("\n3. 测试按类型分组账号...")
    grouped = service.list_accounts_by_type()
    print(f"   - ChatGPT 账号数: {len(grouped['chatgpt'])}")
    print(f"   - Antigravity 账号数: {len(grouped['antigravity'])}")
    
    for account_type, accounts_list in grouped.items():
        if accounts_list:
            print(f"\n   {account_type.upper()} 账号:")
            for acc in accounts_list:
                print(f"     - {acc['alias']}: {acc['email']}")
    
    # 4. 测试刷新 Antigravity 账号（会失败，因为是测试 token）
    print("\n4. 测试刷新 Antigravity 账号...")
    try:
        if "test-google" in accounts:
            snapshot = service.refresh_antigravity_account_usage("test-google")
            print(f"   ✓ 刷新成功: {snapshot}")
    except Exception as e:
        print(f"   ✗ 刷新失败（预期行为，因为使用测试 token）: {e}")
    
    # 5. 清理测试账号
    print("\n5. 清理测试账号...")
    try:
        if "test-google" in service.get_accounts():
            service.remove_account("test-google")
            print("   ✓ 清理成功")
    except Exception as e:
        print(f"   ✗ 清理失败: {e}")
    
    print("\n" + "=" * 60)
    print("测试完成！")
    print("=" * 60)

if __name__ == "__main__":
    test_antigravity_integration()
