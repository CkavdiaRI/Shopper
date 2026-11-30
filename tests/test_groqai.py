import json
from decimal import Decimal

import httpx
import pytest

from app.services.ai_service import AiService

GROQ = "https://api.groq.com/openai/v1/chat/completions"
PEN = {"id": "7", "title": "Pen", "category": "office", "price": Decimal("2.00"), "description": "A blue pen"}

@pytest.fixture
async def ai():
    client = httpx.AsyncClient()
    yield AiService(client, "test-key", GROQ)
    await client.aclose()

def sent_prompt(route):
    return json.loads(route.calls.last.request.content)["messages"][1]["content"]

def groq_says(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

async def test_a_good_answer_is_trimmed_and_returned(ai, respx_mock):
    respx_mock.post(GROQ).mock(return_value=groq_says("  Buy a pen!  "))

    assert await ai.make_pitch(PEN) == "Buy a pen!"


async def test_we_send_the_key_and_the_product(ai, respx_mock):
    route = respx_mock.post(GROQ).mock(return_value=groq_says("ok"))

    await ai.make_pitch(PEN)

    assert route.calls.last.request.headers["Authorization"] == "Bearer test-key"
    assert "Pen" in sent_prompt(route)
    assert "$2.00" in sent_prompt(route)


async def test_a_product_without_details_does_not_tell_the_model_none(ai, respx_mock):
    route = respx_mock.post(GROQ).mock(return_value=groq_says("ok"))

    await ai.make_pitch({**PEN, "category": None, "description": None})

    assert "None" not in sent_prompt(route)
