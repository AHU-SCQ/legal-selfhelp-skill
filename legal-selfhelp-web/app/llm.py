"""LLM 客户端:OpenAI 兼容 Chat Completions,SSE 流式 + 非流式(JSON 模式);含 mock 模式便于无 Key 测试。"""
from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator

import httpx

from .config import Settings


class LLMError(Exception):
    pass


def _headers(settings: Settings) -> dict:
    return {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.llm_api_key}",
    }


async def stream_chat(settings: Settings, messages: list[dict]) -> AsyncIterator[str]:
    if settings.is_mock:
        async for chunk in _mock_stream(messages):
            yield chunk
        return

    if not settings.llm_api_key:
        raise LLMError(
            "服务端未配置 LLM_API_KEY。请把 legal-selfhelp-web/.env.example 复制为 .env "
            "并填入 API Key;或先设 LLM_PROVIDER=mock 体验界面。"
        )

    url = f"{settings.llm_base_url}/chat/completions"
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": settings.temperature,
        "stream": True,
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=20.0)) as client:
            async with client.stream("POST", url, json=payload, headers=_headers(settings)) as resp:
                if resp.status_code != 200:
                    body = (await resp.aread()).decode("utf-8", "replace")[:500]
                    raise LLMError(f"模型接口返回 {resp.status_code}:{body}")
                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                        delta = obj["choices"][0].get("delta", {}).get("content")
                    except (ValueError, KeyError, IndexError):
                        continue
                    if delta:
                        yield delta
    except httpx.HTTPError as e:
        raise LLMError(f"无法连接模型接口({e.__class__.__name__})") from e


async def complete(
    settings: Settings,
    messages: list[dict],
    json_mode: bool = False,
    temperature: float | None = None,
) -> str:
    """非流式补全;json_mode=True 时请求模型输出 JSON 对象。"""
    if settings.is_mock:
        raise LLMError("mock 模式不支持结构化输出")
    if not settings.llm_api_key:
        raise LLMError("服务端未配置 LLM_API_KEY")

    url = f"{settings.llm_base_url}/chat/completions"
    payload = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": temperature if temperature is not None else settings.temperature,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=20.0)) as client:
            resp = await client.post(url, json=payload, headers=_headers(settings))
            if resp.status_code != 200:
                body = resp.text[:500]
                raise LLMError(f"模型接口返回 {resp.status_code}:{body}")
            obj = resp.json()
            return obj["choices"][0]["message"]["content"]
    except httpx.HTTPError as e:
        raise LLMError(f"无法连接模型接口({e.__class__.__name__})") from e


async def _mock_stream(messages: list[dict]) -> AsyncIterator[str]:
    user = messages[-1]["content"] if messages else ""
    reply = (
        "【重要提示】\n"
        "本工具是面向“自己打官司的人”的辅助工具，提供法律常识、程序指引与文书草稿，"
        "不构成执业律师出具的法律意见；涉及金额较大、人身自由、刑事风险时，"
        "请在立案前、开庭前、签字前咨询执业律师。\n\n"
        f"已收到你的问题:「{user[:60]}」\n\n"
        "当前是 **mock 演示模式**（未配置真实模型），这是流式输出的示例文本：\n\n"
        "- 配置 `legal-selfhelp-web/.env` 中的 `LLM_API_KEY` 后，即可获得基于"
        "《中华人民共和国民法典》等离线法条库的真实法律分析。\n"
        "- 你可以先补充：对方身份与联系方式、金额、时间、证据（转账记录/聊天/合同）等关键信息。\n\n"
        "下一步建议：点击右上角「重新开始」清空对话，或直接提问“帮我写一份起诉状”。"
    )
    for i in range(0, len(reply), 6):
        yield reply[i : i + 6]
        await asyncio.sleep(0.02)