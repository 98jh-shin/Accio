"""
Redis 클라이언트 - 대화 히스토리 관리 (user_id 기반)
"""
import os
import json
import time
import redis.asyncio as aioredis
import logging
from typing import List, Dict, Optional
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

class RedisClient:
    def __init__(self):
        """Redis 클라이언트 초기화"""
        self.redis = None
        self.redis_url = os.getenv("REDIS_URL", "redis://localhost:6379")

        # TTL 설정 (환경변수에서 읽기, 없으면 기본값)
        self.ttl_conversations = int(os.getenv("REDIS_TTL_CONVERSATIONS", 604800))  # 7일

        # 메모리 폴백 캐시 (Redis 쓰기 실패 시 사용) - read-only replica 대응
        self._memory_cache = {
            "conversations": {},      # {f"{user_id}:{conv_id}": {"messages": [...], "expires_at": timestamp}}
            "latest_conversation": {},  # {user_id: {"conv_id": "...", "expires_at": timestamp}}
            "latest_results": {},     # {user_id: {"conv_id": "...", "payload": {...}, "expires_at": timestamp}}
            "conversation_list": {},  # {user_id: {"list": [...], "expires_at": timestamp}}
        }

        logger.info(f"\n{'='*60}")
        logger.info("[Redis] Initializing Redis Client...")
        logger.info(f"[Redis] Redis URL: {self.redis_url}")
        logger.info(f"[Redis] TTL - Conversations: {self.ttl_conversations}s ({self.ttl_conversations//86400}d)")
        logger.info(f"[Redis] Memory fallback: Enabled (for read-only replica)")
        logger.info(f"{'='*60}\n")

    async def connect(self):
        """Redis에 연결"""
        try:
            self.redis = await aioredis.from_url(
                self.redis_url,
                encoding="utf-8",
                decode_responses=True
            )
            # 연결 테스트
            await self.redis.ping()
            logger.info("[Redis] ✓ Successfully connected to Redis")
            return True
        except Exception as e:
            logger.error(f"[Redis] ✗ Failed to connect to Redis: {e}")
            self.redis = None
            return False

    async def disconnect(self):
        """Redis 연결 종료"""
        if self.redis:
            await self.redis.close()
            logger.info("[Redis] Disconnected from Redis")

    # ========================
    # 대화 히스토리 관련 메서드 (user_id 기반)
    # ========================

    async def get_conversation(self, user_id: str, conversation_id: str) -> List[Dict]:
        """
        대화 히스토리 조회

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID

        Returns:
            대화 메시지 리스트
        """
        if not self.redis:
            # 메모리 폴백에서 조회
            conv_key = f"{user_id}:{conversation_id}"
            if conv_key in self._memory_cache["conversations"]:
                cached = self._memory_cache["conversations"][conv_key]
                if time.time() < cached["expires_at"]:
                    logger.info(f"[Memory] ✓ Conversation loaded from memory: {conversation_id}")
                    return cached["messages"]
            logger.warning("Redis not connected, conversation not found in memory")
            return []

        try:
            key = f"conversation:{user_id}:{conversation_id}"
            data = await self.redis.get(key)

            if data:
                return json.loads(data)

            # Redis에 없으면 메모리 폴백 확인
            conv_key = f"{user_id}:{conversation_id}"
            if conv_key in self._memory_cache["conversations"]:
                cached = self._memory_cache["conversations"][conv_key]
                if time.time() < cached["expires_at"]:
                    logger.info(f"[Memory] ✓ Conversation loaded from memory (fallback): {conversation_id}")
                    return cached["messages"]

            return []
        except Exception as e:
            logger.error(f"Error getting conversation {user_id}:{conversation_id}: {e}")
            # 에러 발생 시 메모리 폴백 확인
            conv_key = f"{user_id}:{conversation_id}"
            if conv_key in self._memory_cache["conversations"]:
                cached = self._memory_cache["conversations"][conv_key]
                if time.time() < cached["expires_at"]:
                    logger.info(f"[Memory] ✓ Conversation loaded from memory (error fallback): {conversation_id}")
                    return cached["messages"]
            return []

    async def add_message(
        self,
        user_id: str,
        conversation_id: str,
        role: str,
        content: str
    ) -> bool:
        """
        대화에 메시지 추가

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID
            role: 역할 ("user" 또는 "assistant")
            content: 메시지 내용

        Returns:
            성공 여부
        """
        if not self.redis:
            logger.warning("Redis not connected, cannot add message")
            return False

        try:
            key = f"conversation:{user_id}:{conversation_id}"

            # 기존 대화 조회 (최근 10개만)
            existing_data = await self.redis.get(key)
            if existing_data:
                messages = json.loads(existing_data)
                # 최근 10개 유지
                if len(messages) >= 20:
                    messages = messages[-18:]
            else:
                messages = []

            # 새 메시지 추가
            messages.append({
                "role": role,
                "content": content
            })

            # Redis에 저장 (TTL 적용)
            await self.redis.setex(
                key,
                self.ttl_conversations,
                json.dumps(messages, ensure_ascii=False)
            )

            return True
        except Exception as e:
            logger.error(f"Error adding message to conversation {user_id}:{conversation_id}: {e}")
            return False

    async def delete_user_conversations(self, user_id: str) -> bool:
        """
        사용자의 모든 대화 삭제 (로그아웃 시 호출)

        Args:
            user_id: 사용자 ID

        Returns:
            성공 여부
        """
        # 메모리 캐시에서 삭제
        try:
            # conversations 캐시에서 해당 user_id의 모든 대화 삭제
            keys_to_delete = [k for k in self._memory_cache["conversations"].keys() if k.startswith(f"{user_id}:")]
            for key in keys_to_delete:
                del self._memory_cache["conversations"][key]

            # latest_conversation 삭제
            if user_id in self._memory_cache["latest_conversation"]:
                del self._memory_cache["latest_conversation"][user_id]

            # conversation_list 삭제
            if user_id in self._memory_cache["conversation_list"]:
                del self._memory_cache["conversation_list"][user_id]

            if keys_to_delete:
                logger.info(f"[Memory] Deleted {len(keys_to_delete)} conversations from memory for user {user_id}")
        except Exception as e:
            logger.error(f"[Memory] Error deleting conversations from memory for user {user_id}: {e}")

        if not self.redis:
            return True

        try:
            # 해당 user_id의 모든 conversation 키 조회
            pattern = f"conversation:{user_id}:*"
            keys = await self.redis.keys(pattern)

            if keys:
                # 모든 키 삭제
                await self.redis.delete(*keys)
                logger.info(f"Deleted {len(keys)} conversations for user {user_id}")
                return True
            return True
        except Exception as e:
            logger.error(f"Error deleting conversations for user {user_id}: {e}")
            return False

    async def delete_conversation(self, user_id: str, conversation_id: str) -> bool:
        """
        특정 대화 삭제

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID

        Returns:
            성공 여부
        """
        if not self.redis:
            return False

        try:
            key = f"conversation:{user_id}:{conversation_id}"
            await self.redis.delete(key)
            return True
        except Exception as e:
            logger.error(f"Error deleting conversation {user_id}:{conversation_id}: {e}")
            return False

    # ========================
    # 최근 본 상품 캐시 관련 메서드
    # ========================

    async def get_recently_viewed(self, user_id: str) -> Optional[List[Dict]]:
        """
        최근 본 상품 캐시 조회 (Redis)

        Args:
            user_id: 사용자 ID

        Returns:
            캐시된 최근 본 상품 리스트 또는 None
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return None

        try:
            key = f"recently_viewed:{user_id}"
            data = await self.redis.get(key)

            if data:
                items = json.loads(data)
                item_count = len(items) if items else 0
                logger.info(f"[Redis] 🚀 최근 본 상품 캐시 히트: user {user_id}, {item_count}개 상품")
                return items
            logger.info(f"[Redis] 📦 캐시 미스: user {user_id}, DB에서 조회 필요")
            return None
        except Exception as e:
            logger.error(f"[Redis] ❌ 캐시 조회 실패: user {user_id}, Error: {e}")
            return None

    async def set_recently_viewed(self, user_id: str, items: List[Dict]) -> bool:
        """
        최근 본 상품 캐시 저장 (Redis, TTL: 1시간)

        Args:
            user_id: 사용자 ID
            items: 최근 본 상품 리스트

        Returns:
            성공 여부
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return False

        try:
            key = f"recently_viewed:{user_id}"
            ttl = 3600  # 1시간 TTL

            # JSON 인코더로 datetime 자동 변환
            await self.redis.setex(
                key,
                ttl,
                json.dumps(items, ensure_ascii=False, default=str)
            )
            item_count = len(items) if items else 0
            logger.info(f"[Redis] 💾 최근 본 상품 캐시 저장: user {user_id}, {item_count}개 상품, TTL 1시간")
            return True
        except Exception as e:
            logger.error(f"[Redis] ❌ 최근 본 상품 캐시 저장 실패: user {user_id}, Error: {e}")
            return False

    async def delete_recently_viewed(self, user_id: str) -> bool:
        """
        최근 본 상품 캐시 삭제 (로그아웃 시 호출)

        Args:
            user_id: 사용자 ID

        Returns:
            성공 여부
        """
        if not self.redis:
            return False

        try:
            key = f"recently_viewed:{user_id}"
            result = await self.redis.delete(key)
            if result:
                logger.info(f"[Redis] 🗑️ 최근 본 상품 캐시 삭제: user {user_id}")
            else:
                logger.info(f"[Redis] ℹ️ 삭제할 캐시 없음: user {user_id}")
            return True
        except Exception as e:
            logger.error(f"[Redis] ❌ 캐시 삭제 실패: user {user_id}, Error: {e}")
            return False

    # ========================
    # Multi Search 추천 상품 관련 메서드
    # ========================

    async def set_recommended_products(
        self,
        user_id: str,
        conversation_id: str,
        products: List[Dict]
    ) -> bool:
        """
        Multi Search의 추천 상품 저장 (각 카테고리의 첫 번째 상품)

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID
            products: 추천 상품 리스트 (각 카테고리의 첫 번째 상품)

        Returns:
            성공 여부
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return False

        try:
            key = f"recommended_products:{user_id}:{conversation_id}"
            ttl = 3600  # 1시간 TTL

            await self.redis.setex(
                key,
                ttl,
                json.dumps(products, ensure_ascii=False, default=str)
            )
            logger.info(f"[Redis] 추천 상품 저장: user {user_id}, {len(products)}개 상품")
            return True
        except Exception as e:
            logger.error(f"[Redis] 추천 상품 저장 실패: {e}")
            return False

    async def get_recommended_products(
        self,
        user_id: str,
        conversation_id: str
    ) -> Optional[List[Dict]]:
        """
        Multi Search의 추천 상품 조회

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID

        Returns:
            추천 상품 리스트 또는 None
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return None

        try:
            key = f"recommended_products:{user_id}:{conversation_id}"
            data = await self.redis.get(key)

            if data:
                products = json.loads(data)
                logger.info(f"[Redis] 추천 상품 조회: user {user_id}, {len(products)}개 상품")
                return products
            logger.debug(f"[Redis] 추천 상품 없음: user {user_id}")
            return None
        except Exception as e:
            logger.error(f"[Redis] 추천 상품 조회 실패: {e}")
            return None

    # ========================
    # 최근 검색 결과 관련 메서드 (번호 선택 담기용)
    # ========================

    async def set_recent_search_results(
        self,
        user_id: str,
        conversation_id: str,
        products: List[Dict]
    ) -> bool:
        """
        최근 검색 결과 저장 (번호로 상품 선택 시 사용)

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID
            products: 검색된 상품 리스트

        Returns:
            성공 여부
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return False

        try:
            key = f"recent_search:{user_id}:{conversation_id}"
            ttl = 3600  # 1시간 TTL

            await self.redis.setex(
                key,
                ttl,
                json.dumps(products, ensure_ascii=False, default=str)
            )
            logger.info(f"[Redis] 최근 검색 결과 저장: user {user_id}, {len(products)}개 상품")
            return True
        except Exception as e:
            logger.error(f"[Redis] 최근 검색 결과 저장 실패: {e}")
            return False

    async def get_recent_search_results(
        self,
        user_id: str,
        conversation_id: str
    ) -> Optional[List[Dict]]:
        """
        최근 검색 결과 조회

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID

        Returns:
            검색된 상품 리스트 또는 None
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return None

        try:
            key = f"recent_search:{user_id}:{conversation_id}"
            data = await self.redis.get(key)

            if data:
                products = json.loads(data)
                logger.info(f"[Redis] 최근 검색 결과 조회: user {user_id}, {len(products)}개 상품")
                return products
            logger.debug(f"[Redis] 최근 검색 결과 없음: user {user_id}")
            return None
        except Exception as e:
            logger.error(f"[Redis] 최근 검색 결과 조회 실패: {e}")
            return None

    # ========================
    # 검색 캐시 관련 메서드 (추가)
    # ========================

    async def get_search_cache(self, cache_key: str) -> Optional[Dict]:
        """
        검색 캐시 조회 (데이터 검증 포함)
        
        Args:
            cache_key: 캐시 키
            
        Returns:
            캐시된 검색 결과 또는 None
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return None

        try:
            cached_data = await self.redis.get(cache_key)
            if cached_data:
                result = json.loads(cached_data)

                # 데이터 구조 검증
                if isinstance(result, dict) and 'items' in result and 'total' in result:
                    logger.info(f"[Redis] 검색 캐시 히트: {result.get('total', 0)}개 상품")
                    return result
                else:
                    # 잘못된 데이터 형식 - 캐시 삭제
                    logger.warning(f"[Redis] 캐시 데이터 형식 오류, 삭제 후 재조회: {cache_key}")
                    await self.redis.delete(cache_key)
                    return None

            logger.debug(f"[Redis] 캐시 미스")
            return None

        except json.JSONDecodeError as e:
            logger.error(f"[Redis] JSON 파싱 실패: {e}, 캐시 삭제")
            # 손상된 캐시 삭제
            try:
                await self.redis.delete(cache_key)
            except Exception:
                pass
            return None

        except Exception as e:
            logger.error(f"[Redis] 캐시 조회 실패: {e}")
            return None

    async def set_search_cache(
        self, 
        cache_key: str, 
        data: Dict, 
        ttl: Optional[int] = None,
        max_size: int = 1_000_000  # 1MB 제한
    ) -> bool:
        """
        검색 캐시 저장 (크기 제한 포함)
        
        Args:
            cache_key: 캐시 키
            data: 저장할 데이터
            ttl: TTL (초), None이면 환경변수 사용
            max_size: 최대 캐시 크기 (바이트)
            
        Returns:
            성공 여부
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return False

        try:
            # TTL 기본값 (환경변수에서 읽기)
            if ttl is None:
                ttl = int(os.getenv("REDIS_TTL_SEARCH", 600))  # 기본 10분

            # 직렬화
            cache_data = json.dumps(data, ensure_ascii=False, default=str)

            # 크기 체크
            data_size = len(cache_data.encode('utf-8'))
            if data_size > max_size:
                logger.warning(
                    f"[Redis] 캐시 크기 초과 ({data_size:,} bytes > {max_size:,} bytes), 캐싱 스킵"
                )
                return False

            # Redis 저장
            await self.redis.setex(cache_key, ttl, cache_data)
            logger.info(f"[Redis] 검색 캐시 저장: {len(data.get('items', []))}개 상품, TTL {ttl}초")
            return True

        except Exception as e:
            logger.error(f"[Redis] 캐시 저장 실패: {e}")
            return False
        
    async def save_conversation(self, user_id: str, conversation_id: str, messages: list) -> bool:
        # 전체 메시지 스냅샷을 한 번에 저장하고 동일 TTL로 최신 conv_id도 기록
        # 키: conversation:{user_id}:{conversation_id}, 최신 키: conversation:last:{user_id}
        if not self.redis:
            logger.warning("[Redis] Redis not connected, using memory fallback")
            # 메모리 폴백 사용
            expires_at = time.time() + self.ttl_conversations
            conv_key = f"{user_id}:{conversation_id}"
            self._memory_cache["conversations"][conv_key] = {
                "messages": messages,
                "expires_at": expires_at
            }
            self._memory_cache["latest_conversation"][user_id] = {
                "conv_id": conversation_id,
                "expires_at": expires_at
            }
            # 대화 목록 갱신
            if user_id not in self._memory_cache["conversation_list"]:
                self._memory_cache["conversation_list"][user_id] = {
                    "list": [],
                    "expires_at": expires_at
                }
            # 중복 제거 후 앞에 추가, 최대 10개 유지
            conv_list = self._memory_cache["conversation_list"][user_id]["list"]
            if conversation_id in conv_list:
                conv_list.remove(conversation_id)
            conv_list.insert(0, conversation_id)
            self._memory_cache["conversation_list"][user_id]["list"] = conv_list[:10]
            self._memory_cache["conversation_list"][user_id]["expires_at"] = expires_at
            logger.info(f"[Memory] ✓ Conversation saved to memory: {user_id}:{conversation_id}")
            return True

        key = f"conversation:{user_id}:{conversation_id}"
        try:
            await self.redis.setex(key, self.ttl_conversations, json.dumps(messages, ensure_ascii=False))
            await self.redis.setex(f"conversation:last:{user_id}", self.ttl_conversations, conversation_id)
            # 최근 대화 목록 갱신 (중복 제거 후 앞에 추가, 최대 10개 유지)
            list_key = f"conversation:list:{user_id}"
            await self.redis.lrem(list_key, 0, conversation_id)
            await self.redis.lpush(list_key, conversation_id)
            await self.redis.ltrim(list_key, 0, 9)
            return True
        except Exception as e:
            error_msg = str(e).lower()
            # read-only replica 에러인 경우 메모리 폴백 사용
            if "readonly" in error_msg or "read only" in error_msg:
                logger.warning(f"[Redis] ⚠️ Read-only replica detected, using memory fallback: {e}")
                expires_at = time.time() + self.ttl_conversations
                conv_key = f"{user_id}:{conversation_id}"
                self._memory_cache["conversations"][conv_key] = {
                    "messages": messages,
                    "expires_at": expires_at
                }
                self._memory_cache["latest_conversation"][user_id] = {
                    "conv_id": conversation_id,
                    "expires_at": expires_at
                }
                # 대화 목록 갱신
                if user_id not in self._memory_cache["conversation_list"]:
                    self._memory_cache["conversation_list"][user_id] = {
                        "list": [],
                        "expires_at": expires_at
                    }
                conv_list = self._memory_cache["conversation_list"][user_id]["list"]
                if conversation_id in conv_list:
                    conv_list.remove(conversation_id)
                conv_list.insert(0, conversation_id)
                self._memory_cache["conversation_list"][user_id]["list"] = conv_list[:10]
                self._memory_cache["conversation_list"][user_id]["expires_at"] = expires_at
                logger.info(f"[Memory] ✓ Conversation saved to memory (fallback): {user_id}:{conversation_id}")
                return True
            else:
                logger.error(f"[Redis] save_conversation 실패: {e}")
                return False

    async def get_latest_conversation(self, user_id:str) -> tuple[Optional[str], list]:
        # 최신 conv_id를 읽어온 뒤 해당 대화 메시지 리스트를 함께 반환
        # 없으면 (None, []) 반환
        if not self.redis:
            # 메모리 폴백에서 조회
            if user_id in self._memory_cache["latest_conversation"]:
                cached = self._memory_cache["latest_conversation"][user_id]
                # TTL 체크
                if time.time() < cached["expires_at"]:
                    conv_id = cached["conv_id"]
                    conv_key = f"{user_id}:{conv_id}"
                    if conv_key in self._memory_cache["conversations"]:
                        conv_data = self._memory_cache["conversations"][conv_key]
                        if time.time() < conv_data["expires_at"]:
                            logger.info(f"[Memory] ✓ Latest conversation loaded from memory: {conv_id}")
                            return conv_id, conv_data["messages"]
            return None, []

        try:
            conv_id = await self.redis.get(f"conversation:last:{user_id}")
            if not conv_id:
                # Redis에 없으면 메모리 폴백 확인
                if user_id in self._memory_cache["latest_conversation"]:
                    cached = self._memory_cache["latest_conversation"][user_id]
                    if time.time() < cached["expires_at"]:
                        conv_id = cached["conv_id"]
                        conv_key = f"{user_id}:{conv_id}"
                        if conv_key in self._memory_cache["conversations"]:
                            conv_data = self._memory_cache["conversations"][conv_key]
                            if time.time() < conv_data["expires_at"]:
                                logger.info(f"[Memory] ✓ Latest conversation loaded from memory (fallback): {conv_id}")
                                return conv_id, conv_data["messages"]
                return None, []
            msgs = await self.get_conversation(user_id, conv_id)
            return conv_id, msgs
        except Exception as e:
            logger.error(f"[Redis] get_latest_conversation 실패: {e}")
            # 에러 발생 시 메모리 폴백 확인
            if user_id in self._memory_cache["latest_conversation"]:
                cached = self._memory_cache["latest_conversation"][user_id]
                if time.time() < cached["expires_at"]:
                    conv_id = cached["conv_id"]
                    conv_key = f"{user_id}:{conv_id}"
                    if conv_key in self._memory_cache["conversations"]:
                        conv_data = self._memory_cache["conversations"][conv_key]
                        if time.time() < conv_data["expires_at"]:
                            logger.info(f"[Memory] ✓ Latest conversation loaded from memory (error fallback): {conv_id}")
                            return conv_id, conv_data["messages"]
            return None, []
        
    async def set_latest_conversation(self, user_id:str, conversation_id: str) -> bool:
        # 현재 대화 ID를 "최근 대화" 키(conversation:last:{user_id})에 TTL과 함께 기록
        # save_conversation 대신 최신 conv_id만 갱신해야 할 때 사용
        if not self.redis:
            return False
        try:
            await self.redis.setex(f"conversation:last:{user_id}", self.ttl_conversations, conversation_id)
            return True
        except Exception as e:
            logger.error(f"[Redis] set_latest_conversation 실패: {e}")
            return False
        
    async def set_latest_results(self, user_id: str, conversation_id: str, payload: dict, ttl: int = 86400) -> bool:
        """
        최신 검색/추천 결과 캐시 (action payload 전체 저장)
        payload 예시: {"type": "SEARCH", "params": {...}} 또는 {"type": "MULTISEARCH", ...}
        """
        if not self.redis:
            logger.warning("[Redis] Redis not connected, using memory fallback for latest_results")
            # 메모리 폴백 사용
            expires_at = time.time() + ttl
            self._memory_cache["latest_results"][user_id] = {
                "conv_id": conversation_id,
                "payload": payload,
                "expires_at": expires_at
            }
            logger.info(f"[Memory] ✓ Latest results saved to memory: {user_id}")
            return True

        try:
            key = f"conversation:latest_results:{user_id}"
            data = {"conversation_id": conversation_id, "payload": payload}
            await self.redis.setex(key, ttl, json.dumps(data, ensure_ascii=False, default=str))
            return True
        except Exception as e:
            error_msg = str(e).lower()
            # read-only replica 에러인 경우 메모리 폴백 사용
            if "readonly" in error_msg or "read only" in error_msg:
                logger.warning(f"[Redis] ⚠️ Read-only replica detected, using memory fallback for latest_results: {e}")
                expires_at = time.time() + ttl
                self._memory_cache["latest_results"][user_id] = {
                    "conv_id": conversation_id,
                    "payload": payload,
                    "expires_at": expires_at
                }
                logger.info(f"[Memory] ✓ Latest results saved to memory (fallback): {user_id}")
                return True
            else:
                logger.error(f"[Redis] set_latest_results 실패: {e}")
                return False
    
    async def get_latest_results(self, user_id: str) -> tuple[Optional[str], dict]:
        # 최신 결과 조회
        if not self.redis:
            # 메모리 폴백에서 조회
            if user_id in self._memory_cache["latest_results"]:
                cached = self._memory_cache["latest_results"][user_id]
                # TTL 체크
                if time.time() < cached["expires_at"]:
                    logger.info(f"[Memory] ✓ Latest results loaded from memory: {user_id}")
                    return cached["conv_id"], cached["payload"]
            return None, {}

        try:
            key = f"conversation:latest_results:{user_id}"
            data = await self.redis.get(key)
            if not data:
                # Redis에 없으면 메모리 폴백 확인
                if user_id in self._memory_cache["latest_results"]:
                    cached = self._memory_cache["latest_results"][user_id]
                    if time.time() < cached["expires_at"]:
                        logger.info(f"[Memory] ✓ Latest results loaded from memory (fallback): {user_id}")
                        return cached["conv_id"], cached["payload"]
                return None, {}
            payload = json.loads(data)
            return payload.get("conversation_id"), payload.get("payload", {})
        except Exception as e:
            logger.error(f"[Redis] get_latest_results 실패: {e}")
            # 에러 발생 시 메모리 폴백 확인
            if user_id in self._memory_cache["latest_results"]:
                cached = self._memory_cache["latest_results"][user_id]
                if time.time() < cached["expires_at"]:
                    logger.info(f"[Memory] ✓ Latest results loaded from memory (error fallback): {user_id}")
                    return cached["conv_id"], cached["payload"]
            return None, {}

    async def delete_latest_results(self, user_id: str) -> bool:
        """
        최신 검색/추천 결과 캐시 삭제 (로그아웃 시 호출)
        """
        # 메모리 캐시에서 삭제
        try:
            if user_id in self._memory_cache["latest_results"]:
                del self._memory_cache["latest_results"][user_id]
                logger.info(f"[Memory] Latest results deleted from memory: user {user_id}")
        except Exception as e:
            logger.error(f"[Memory] Error deleting latest results from memory: {e}")

        if not self.redis:
            return True
        try:
            key = f"conversation:latest_results:{user_id}"
            await self.redis.delete(key)
            logger.info(f"[Redis] 최신 결과 캐시 삭제: user {user_id}")
            return True
        except Exception as e:
            logger.error(f"[Redis] 최신 결과 캐시 삭제 실패: {e}")
            return False

    async def get_conversation_list(self, user_id: str, limit: int = 10) -> List[str]:
        """
        사용자별 최근 대화 ID 목록 조회 (최신 순)
        """
        if not self.redis:
            # 메모리 폴백에서 조회
            if user_id in self._memory_cache["conversation_list"]:
                cached = self._memory_cache["conversation_list"][user_id]
                # TTL 체크
                if time.time() < cached["expires_at"]:
                    logger.info(f"[Memory] ✓ Conversation list loaded from memory: {user_id}")
                    return cached["list"][:limit]
            return []

        try:
            key = f"conversation:list:{user_id}"
            conv_ids = await self.redis.lrange(key, 0, limit - 1)
            if not conv_ids:
                # Redis에 없으면 메모리 폴백 확인
                if user_id in self._memory_cache["conversation_list"]:
                    cached = self._memory_cache["conversation_list"][user_id]
                    if time.time() < cached["expires_at"]:
                        logger.info(f"[Memory] ✓ Conversation list loaded from memory (fallback): {user_id}")
                        return cached["list"][:limit]
            return conv_ids or []
        except Exception as e:
            logger.error(f"[Redis] 대화 목록 조회 실패: {e}")
            # 에러 발생 시 메모리 폴백 확인
            if user_id in self._memory_cache["conversation_list"]:
                cached = self._memory_cache["conversation_list"][user_id]
                if time.time() < cached["expires_at"]:
                    logger.info(f"[Memory] ✓ Conversation list loaded from memory (error fallback): {user_id}")
                    return cached["list"][:limit]
            return []

    # ========================
    # 세션 컨텍스트 메모리 (최근 조회 정보 저장)
    # ========================

    async def set_session_context(
        self,
        user_id: str,
        conversation_id: str,
        context_type: str,
        data: Dict,
        ttl: int = 3600
    ) -> bool:
        """
        세션 컨텍스트 저장 (최근 조회한 주문, 상품 등)

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID
            context_type: 컨텍스트 타입 ("recent_order", "selected_product" 등)
            data: 저장할 데이터
            ttl: TTL (초, 기본 1시간)

        Returns:
            성공 여부
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return False

        try:
            key = f"session_context:{user_id}:{conversation_id}:{context_type}"
            await self.redis.setex(
                key,
                ttl,
                json.dumps(data, ensure_ascii=False, default=str)
            )
            logger.info(f"[Redis] 세션 컨텍스트 저장: {context_type} for user {user_id}")
            return True
        except Exception as e:
            logger.error(f"[Redis] 세션 컨텍스트 저장 실패: {e}")
            return False

    async def get_session_context(
        self,
        user_id: str,
        conversation_id: str,
        context_type: str
    ) -> Optional[Dict]:
        """
        세션 컨텍스트 조회

        Args:
            user_id: 사용자 ID
            conversation_id: 대화 ID
            context_type: 컨텍스트 타입

        Returns:
            저장된 데이터 또는 None
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return None

        try:
            key = f"session_context:{user_id}:{conversation_id}:{context_type}"
            data = await self.redis.get(key)

            if data:
                result = json.loads(data)
                logger.info(f"[Redis] 세션 컨텍스트 조회: {context_type} for user {user_id}")
                return result

            logger.debug(f"[Redis] 세션 컨텍스트 없음: {context_type}")
            return None
        except Exception as e:
            logger.error(f"[Redis] 세션 컨텍스트 조회 실패: {e}")
            return None

    async def get_all_session_contexts(
        self,
        user_id: str,
        conversation_id: str
    ) -> Dict[str, Dict]:
        """
        현재 세션의 모든 컨텍스트 조회

        Returns:
            {"recent_order": {...}, "selected_product": {...}, ...}
        """
        if not self.redis:
            logger.warning("Redis not connected")
            return {}

        try:
            pattern = f"session_context:{user_id}:{conversation_id}:*"
            keys = await self.redis.keys(pattern)

            contexts = {}
            for key in keys:
                # key 형식: session_context:{user_id}:{conversation_id}:{context_type}
                context_type = key.split(":")[-1]
                data = await self.redis.get(key)
                if data:
                    contexts[context_type] = json.loads(data)

            if contexts:
                logger.info(f"[Redis] 세션 컨텍스트 전체 조회: {len(contexts)}개 항목")

            return contexts
        except Exception as e:
            logger.error(f"[Redis] 세션 컨텍스트 전체 조회 실패: {e}")
            return {}

    async def delete_session_context(
        self,
        user_id: str,
        conversation_id: str,
        context_type: Optional[str] = None
    ) -> bool:
        """
        세션 컨텍스트 삭제

        Args:
            context_type: None이면 모든 컨텍스트 삭제
        """
        if not self.redis:
            return False

        try:
            if context_type:
                key = f"session_context:{user_id}:{conversation_id}:{context_type}"
                await self.redis.delete(key)
            else:
                # 모든 컨텍스트 삭제
                pattern = f"session_context:{user_id}:{conversation_id}:*"
                keys = await self.redis.keys(pattern)
                if keys:
                    await self.redis.delete(*keys)
                    logger.info(f"[Redis] 세션 컨텍스트 전체 삭제: {len(keys)}개")

            return True
        except Exception as e:
            logger.error(f"[Redis] 세션 컨텍스트 삭제 실패: {e}")
            return False


# 글로벌 Redis 클라이언트 인스턴스
redis_client = RedisClient()
