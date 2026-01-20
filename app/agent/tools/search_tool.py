"""
Web search tool using DuckDuckGo (ddgs).
Allows the AI agent to search the internet for information.
Includes retry logic for rate limits.
"""
import asyncio
import time
from typing import Any

from ddgs import DDGS
from langchain_core.tools import tool


# Simple in-memory cache
_search_cache = {}
_cache_ttl = 300  # 5 minutes


def _get_cached(key: str) -> dict | None:
    """Get cached result if not expired."""
    if key in _search_cache:
        result, timestamp = _search_cache[key]
        if time.time() - timestamp < _cache_ttl:
            return result
        del _search_cache[key]
    return None


def _set_cache(key: str, value: dict):
    """Cache a result."""
    _search_cache[key] = (value, time.time())
    # Limit cache size
    if len(_search_cache) > 100:
        oldest = min(_search_cache.keys(), key=lambda k: _search_cache[k][1])
        del _search_cache[oldest]


def _search_with_retry(
    query: str,
    search_type: str = "text",
    max_results: int = 5,
    region: str = "cn-zh",
    max_retries: int = 3
) -> list[dict[str, str]]:
    """
    Perform search with retry logic for rate limits.
    
    Args:
        query: Search query
        search_type: "text" or "news"
        max_results: Maximum results
        region: Search region
        max_retries: Maximum retry attempts
        
    Returns:
        List of search results
    """
    last_error = None
    
    for attempt in range(max_retries):
        try:
            with DDGS() as ddgs:
                if search_type == "news":
                    results = list(ddgs.news(
                        query,
                        region=region,
                        max_results=max_results,
                        safesearch="moderate"
                    ))
                else:
                    results = list(ddgs.text(
                        query,
                        region=region,
                        max_results=max_results,
                        safesearch="moderate"
                    ))
                return results
                
        except Exception as e:
            last_error = e
            error_str = str(e).lower()
            
            # Check if rate limited
            if "ratelimit" in error_str or "202" in error_str:
                # Wait before retry (exponential backoff)
                wait_time = (2 ** attempt) * 2  # 2, 4, 8 seconds
                time.sleep(wait_time)
                continue
            else:
                # Other errors, don't retry
                raise
    
    # All retries failed
    raise last_error or Exception("搜索失败，请稍后重试")


@tool
async def web_search(
    query: str,
    search_type: str = "general",
    max_results: int = 5
) -> dict[str, Any]:
    """
    联网搜索最新信息。当用户问实时性问题时**必须调用此工具**。
    
    **必须调用此工具的场景（强制）：**
    - 用户问"今天"的新闻、比赛、赛程、天气
    - 用户问"最新"的消息、进展、版本
    - 用户问实时价格、股票、汇率
    - 用户问"现在"的情况、状态
    - 用户问任何需要实时数据的问题
    - 用户问具体日期的事件、新闻
    
    **不要说你无法联网！直接调用此工具搜索！**
    
    Args:
        query: 搜索关键词。要具体，如"NBA 2026年1月13日赛程"
        search_type: "general"(网页) 或 "news"(新闻)
        max_results: 返回结果数量，默认5
    
    Returns:
        包含搜索结果的字典
        
    Example:
        web_search(query="NBA今日比赛赛程", search_type="news")
        web_search(query="Python最新版本", search_type="general")
    """
    # Check cache first
    cache_key = f"{query}:{search_type}:{max_results}"
    cached = _get_cached(cache_key)
    if cached:
        cached["from_cache"] = True
        return cached
    
    try:
        ddgs_type = "news" if search_type == "news" else "text"
        result_type = "新闻" if search_type == "news" else "网页"
        
        # Run synchronous search in thread pool for parallel execution
        results = await asyncio.to_thread(
            _search_with_retry,
            query=query,
            search_type=ddgs_type,
            max_results=max_results
        )
        
        if not results:
            return {
                "success": True,
                "query": query,
                "results": [],
                "message": f"未找到与 '{query}' 相关的{result_type}结果"
            }
        
        # Format results
        formatted_results = []
        for i, r in enumerate(results, 1):
            formatted = {
                "index": i,
                "title": r.get("title", ""),
                "link": r.get("href", r.get("url", r.get("link", ""))),
                "snippet": r.get("body", r.get("snippet", ""))
            }
            if "date" in r:
                formatted["date"] = r["date"]
            if "source" in r:
                formatted["source"] = r["source"]
            formatted_results.append(formatted)
        
        response = {
            "success": True,
            "query": query,
            "search_type": result_type,
            "result_count": len(formatted_results),
            "results": formatted_results,
            "message": f"找到 {len(formatted_results)} 条{result_type}结果"
        }
        
        # Cache the result
        _set_cache(cache_key, response)
        
        return response
        
    except Exception as e:
        error_msg = str(e)
        
        # Provide helpful error message
        if "ratelimit" in error_msg.lower():
            return {
                "success": False,
                "query": query,
                "error": "rate_limit",
                "message": "搜索请求过于频繁，请稍后再试（建议等待30秒）"
            }
        
        return {
            "success": False,
            "query": query,
            "error": error_msg,
            "message": f"搜索失败: {error_msg}"
        }


@tool  
def get_current_date() -> dict[str, str]:
    """
    获取当前日期和时间。用于回答需要知道当前时间的问题。
    
    Returns:
        包含当前日期时间信息的字典
    """
    from datetime import datetime
    
    now = datetime.now()
    
    return {
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
        "weekday": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"][now.weekday()],
        "formatted": now.strftime("%Y年%m月%d日 %H:%M:%S"),
        "timestamp": int(now.timestamp())
    }
