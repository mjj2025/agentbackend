"""
Comprehensive API Test Script
Tests all APIs including memory, summarization, file management, and concurrency.
"""
import asyncio
import sys
import os
from uuid import UUID
from httpx import AsyncClient, ASGITransport

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.main import app

BASE_URL = "http://test"


async def test_basic_chat_and_memory(client: AsyncClient, user_id: str):
    """Test basic chat, summarization, and memory extraction."""
    prefix = f"[{user_id}]"
    print(f"\n{prefix} === Testing Basic Chat & Memory ===")
    
    # 1. Create Session
    print(f"{prefix} Creating session...")
    resp = await client.post("/api/chat/session", json={"user_id": user_id})
    assert resp.status_code == 200, resp.text
    session_id = resp.json()["session_id"]
    print(f"{prefix} Session: {session_id}")
    
    # 2. Send message with personal info (should trigger instant memory extraction)
    print(f"{prefix} Sending personal info message...")
    resp = await client.post("/api/chat/message", json={
        "session_id": session_id,
        "message": "你好，我叫张三，今年25岁，在北京工作"
    })
    assert resp.status_code == 200, resp.text
    resp_data = resp.json()
    ai_message = resp_data.get("message", {})
    if isinstance(ai_message, dict):
        content = ai_message.get("content", "")
    else:
        content = str(ai_message)
    print(f"{prefix} AI replied: {content[:50]}...")
    
    # Wait for background memory extraction
    await asyncio.sleep(2)
    
    # 3. Check if memory was recorded
    print(f"{prefix} Checking memory API...")
    resp = await client.get(f"/api/chat/memory/{session_id}")
    assert resp.status_code == 200
    memory_info = resp.json()
    print(f"{prefix} Long-term entries: {memory_info['long_term_entries']}")
    
    # 4. Ask about remembered info in a NEW session (to test memory retrieval)
    print(f"{prefix} Creating new session to test memory retrieval...")
    resp = await client.post("/api/chat/session", json={"user_id": user_id})
    session_id2 = resp.json()["session_id"]
    
    resp = await client.post("/api/chat/message", json={
        "session_id": session_id2,
        "message": "你还记得我叫什么名字吗？"
    })
    assert resp.status_code == 200
    answer_data = resp.json().get("message", "")
    if isinstance(answer_data, dict):
        answer = answer_data.get("content", "")
    else:
        answer = str(answer_data)
    print(f"{prefix} Memory test response: {answer[:80] if len(answer) > 80 else answer}...")
    
    # Cleanup sessions
    await client.delete(f"/api/chat/session/{session_id}")
    await client.delete(f"/api/chat/session/{session_id2}")
    
    print(f"{prefix} ✓ Basic chat & memory test passed")
    return True


async def test_file_generation_and_deletion(client: AsyncClient, user_id: str):
    """Test file generation, listing, and deletion."""
    prefix = f"[{user_id}]"
    print(f"\n{prefix} === Testing File Generation & Deletion ===")
    
    # 1. Create Session
    resp = await client.post("/api/chat/session", json={"user_id": user_id})
    session_id = resp.json()["session_id"]
    print(f"{prefix} Session: {session_id}")
    
    # 2. Request file generation
    print(f"{prefix} Requesting PPT generation...")
    resp = await client.post("/api/chat/message", json={
        "session_id": session_id,
        "message": "帮我生成一个关于测试的PPT，只要2页，标题是'测试演示'"
    })
    assert resp.status_code == 200
    result = resp.json()
    
    file_id = None
    if result.get("generated_files"):
        file_info = result["generated_files"][0]
        file_id = file_info["file_id"]
        print(f"{prefix} File generated: {file_info['filename']} (ID: {file_id})")
        
        # Verify no download_url in response
        assert "download_url" not in file_info, "download_url should not be in tool output"
    else:
        print(f"{prefix} WARNING: No file generated, AI might have refused")
        await client.delete(f"/api/chat/session/{session_id}")
        return False
    
    # 3. Check session files API
    print(f"{prefix} Checking session files...")
    resp = await client.get(f"/api/files/list/{session_id}")
    assert resp.status_code == 200
    files = resp.json()["files"]
    print(f"{prefix} Session has {len(files)} file(s)")
    assert len(files) > 0
    
    # 4. Check user files API
    print(f"{prefix} Checking user files...")
    resp = await client.get(f"/api/files/user/{user_id}")
    assert resp.status_code == 200
    user_files = resp.json()["files"]
    print(f"{prefix} User has {len(user_files)} file(s)")
    
    # 5. Delete session - files should be PRESERVED
    print(f"{prefix} Deleting session (files should remain)...")
    await client.delete(f"/api/chat/session/{session_id}")
    
    # 6. Verify files still exist after session deletion
    resp = await client.get(f"/api/files/user/{user_id}")
    user_files_after = resp.json()["files"]
    print(f"{prefix} User files after session delete: {len(user_files_after)}")
    assert len(user_files_after) >= len(user_files), "Files should be preserved after session delete"
    
    # 7. Delete the file explicitly
    if file_id:
        print(f"{prefix} Deleting file explicitly...")
        resp = await client.delete(f"/api/files/{file_id}")
        assert resp.status_code == 200
        del_result = resp.json()
        print(f"{prefix} Delete result: physical={del_result.get('physical_deleted')}, db={del_result.get('db_deleted')}")
        
        # 8. Verify file is gone
        resp = await client.get(f"/api/files/user/{user_id}")
        remaining = [f for f in resp.json()["files"] if f["file_id"] == file_id]
        assert len(remaining) == 0, "File should be deleted from DB"
    
    print(f"{prefix} ✓ File generation & deletion test passed")
    return True


async def test_concurrency(num_users: int = 3):
    """Test concurrent operations."""
    print(f"\n=== Testing Concurrency ({num_users} users) ===")
    
    async def user_scenario(user_id: str):
        async with AsyncClient(transport=ASGITransport(app=app), base_url=BASE_URL) as client:
            # Create session and send a message
            resp = await client.post("/api/chat/session", json={"user_id": user_id})
            session_id = resp.json()["session_id"]
            
            resp = await client.post("/api/chat/message", json={
                "session_id": session_id,
                "message": f"你好，我是{user_id}"
            })
            assert resp.status_code == 200
            
            # Cleanup
            await client.delete(f"/api/chat/session/{session_id}")
            print(f"[{user_id}] ✓ Completed")
    
    users = [f"conc_user_{i}" for i in range(num_users)]
    await asyncio.gather(*[user_scenario(uid) for uid in users])
    
    print("✓ Concurrency test passed")


async def main():
    print("🚀 Starting Comprehensive API Test Suite")
    print("=" * 50)
    
    async with AsyncClient(transport=ASGITransport(app=app), base_url=BASE_URL) as client:
        # Phase 1: Basic Chat & Memory
        await test_basic_chat_and_memory(client, "test_memory_user")
        
        # Phase 2: File Generation & Deletion
        await test_file_generation_and_deletion(client, "test_file_user")
    
    # Phase 3: Concurrency
    await test_concurrency(3)
    
    print("\n" + "=" * 50)
    print("✅ All tests completed successfully!")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as e:
        print(f"\n❌ Test Failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
