from fastapi import APIRouter, Request, HTTPException
from jwt import ExpiredSignatureError, InvalidSignatureError
from .redis_client import redis_client
from .auth_router import COOKIE_ACCESS
from .security import decode_token

router = APIRouter(prefix="/chat", tags=["chat"])

def _get_user_id(request: Request):
    token = request.cookies.get(COOKIE_ACCESS)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        payload = decode_token(token)
        if payload.get("scope") != "access":
            raise HTTPException(status_code=401, detail="Invalid token scope")
        return payload.get("sub")
    except ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except InvalidSignatureError:
        raise HTTPException(status_code=401, detail="Invalid token signature")
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")

@router.get("/history/latest")
async def get_latest_chat_history(request: Request):
    user_id = _get_user_id(request)
    conv_id, messages = await redis_client.get_latest_conversation(user_id)
    return {"conversation_id": conv_id, "messages": messages}

@router.get("/latest_results")
async def get_latest_results(request: Request):
    user_id = _get_user_id(request)
    conv_id, payload = await redis_client.get_latest_results(user_id)
    return {"conversation_id": conv_id, "payload": payload}


@router.get("/conversations")
async def list_conversations(request: Request):
    user_id = _get_user_id(request)
    conv_ids = await redis_client.get_conversation_list(user_id)
    return {"conversations": conv_ids}


@router.get("/history/{conversation_id}")
async def get_chat_history_by_id(conversation_id: str, request: Request):
    user_id = _get_user_id(request)
    messages = await redis_client.get_conversation(user_id, conversation_id)
    return {"conversation_id": conversation_id, "messages": messages}
