from fastapi import APIRouter, Request
from .redis_client import redis_client
from .auth_router import COOKIE_ACCESS
from .security import decode_token

router = APIRouter(prefix="/chat", tags=["chat"])

def _get_user_id(request: Request):
    token = request.cookies.get(COOKIE_ACCESS)
    if not token:
        return None
    try:
        payload = decode_token(token)
        if payload.get("scope") == "access":
            return payload.get("sub")
    except Exception:
        return None
    return None

@router.get("/history/latest")
async def get_latest_chat_history(request: Request):
    user_id = _get_user_id(request)
    if not user_id:
        return {"conversation_id": None, "messages": []}
    conv_id, messages = await redis_client.get_latest_conversation(user_id)
    return {"conversation_id": conv_id, "messages": messages}

@router.get("/latest_results")
async def get_latest_results(request: Request):
    user_id = _get_user_id(request)
    if not user_id:
        return {"conversation_id": None, "payload": {}}
    conv_id, payload = await redis_client.get_latest_results(user_id)
    return {"conversation_id": conv_id, "payload": payload}
