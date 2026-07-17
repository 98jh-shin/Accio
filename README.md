# Accio

AI 쇼핑 어시스턴트를 중심으로 상품 탐색, 장바구니, 주문/결제, 리뷰, 판매자 운영, 관리자 기능을 통합한 E-Commerce 플랫폼입니다.

> 최종 개발 기준: `dev` 브랜치, 2025년 11월 28일 마지막 커밋  
> 기존 프로젝트명: `mall-haebwa`  
> GitHub 저장소명: `Accio`

## 최종 구현물

Accio는 일반 쇼핑몰 화면에 AI 검색/채팅 경험을 붙인 풀스택 쇼핑몰입니다. 사용자는 상품을 둘러보고 장바구니와 찜 목록을 관리하며, 주문/결제 후 리뷰와 취소/반품 요청까지 처리할 수 있습니다. 판매자는 상품, 주문, 클레임, 쿠폰, 정산/배송 설정을 관리할 수 있고, 관리자는 전체 상품과 운영 데이터를 확인할 수 있습니다.

AI 기능은 AWS Bedrock Claude 기반의 Tool Use 구조로 구현되어 있습니다. 사용자의 자연어 요청을 라우팅해 상품 검색, 카테고리 질의, 장바구니/주문/리뷰 등 쇼핑 도메인 도구를 호출하고, Redis에 대화 히스토리를 저장합니다. 상품 검색은 MongoDB 데이터와 Elasticsearch 검색/벡터 검색을 함께 사용하는 구조입니다.

## 주요 기능

- 일반 쇼핑몰
  - 홈, 상품 목록, 상품 상세, 카테고리 탐색
  - 장바구니, 찜 목록, 최근 본 상품, 반복 구매
  - 주문 내역, 결제 성공/실패 처리
  - 주문 취소, 반품 신청, 클레임 이력 조회

- 회원/인증
  - 회원가입, 로그인, 로그아웃
  - JWT access/refresh 쿠키 기반 인증
  - access token 만료 시 프론트엔드 axios 인터셉터에서 refresh 후 재시도

- 리뷰
  - 상품 리뷰 작성, 수정, 삭제
  - 리뷰 이미지 업로드
  - 리뷰 도움돼요 처리
  - 상품별 리뷰 요약
  - 내 리뷰 목록

- AI 쇼핑 경험
  - `/aisearch` AI 검색 페이지
  - 전역 플로팅 AI 채팅 위젯
  - SSE 기반 스트리밍 응답
  - AWS Bedrock Claude Tool Use
  - Router LLM 기반 도구 선택
  - Redis 기반 대화 히스토리
  - 상품 상세 맥락 기반 질의 응답

- 판매자 기능
  - 판매자 등록
  - 상품 등록, 조회, 수정, 삭제
  - 상품 이미지 업로드
  - AI 상품 설명 생성
  - 판매자 주문 관리
  - 판매자 클레임 승인/거절
  - 쿠폰/프로모션 관리
  - 배송, 계좌, 알림, AI 자동화 설정

- 관리자 기능
  - 관리자 권한 확인
  - 상품 관리
  - 대시보드, 주문, 리뷰, 클레임, 프로모션, 설정 탭 UI

- 검색/동기화
  - Elasticsearch 상품 검색
  - 벡터 검색 및 유사 상품 조회
  - MongoDB 상품 데이터 Elasticsearch 동기화
  - 리뷰 수와 평점 필드 부분 동기화

## 기술 스택

- Frontend: React 18, TypeScript, Vite, React Router, Tailwind CSS, Radix UI, lucide-react
- Backend: FastAPI, Python, Motor/PyMongo, Pydantic, JWT, SSE
- Database: MongoDB
- Search: Elasticsearch
- Cache/Session: Redis
- AI: AWS Bedrock Claude Tool Use, Google GenAI 일부 이미지 분석 용도
- Storage: AWS S3 이미지 업로드
- Payment: Toss Payments SDK
- Infra: Docker, Docker Compose

## 프로젝트 구조

```text
Accio/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI 앱 진입점
│   │   ├── *_router.py              # 도메인별 API 라우터
│   │   ├── bedrock_client.py         # AWS Bedrock Claude Tool Use 클라이언트
│   │   ├── tools.py                  # AI 쇼핑 도구 정의/핸들러
│   │   ├── search_client.py          # Elasticsearch 클라이언트
│   │   ├── redis_client.py           # Redis 대화 히스토리
│   │   └── sync_reviews.py           # 리뷰 평점/개수 부분 동기화
│   ├── data/
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── App.tsx                   # 프론트 라우팅
│   │   ├── components/               # 화면/도메인 컴포넌트
│   │   ├── components/admin-tabs/     # 관리자 탭 UI
│   │   ├── context/                  # 전역 앱 상태
│   │   └── api/                      # 프론트 API 모듈
│   ├── Dockerfile
│   └── package.json
├── elasticsearch/
│   ├── Dockerfile
│   └── sync_to_elasticsearch.py
├── docker-compose.yml
├── .env.example
└── .env.docker.example
```

## 실행 방법

### 1. 환경 변수 준비

로컬 실행:

```bash
cp .env.example .env
```

Docker Compose 실행:

```bash
cp .env.docker.example .env.docker
```

필수로 확인할 값:

```env
MONGODB_URL=
MONGODB_DB_NAME=
ELASTICSEARCH_URL=
ELASTICSEARCH_INDEX=
VITE_API_URL=
CORS_ORIGINS=
COOKIE_DOMAIN=
COOKIE_SECURE=
```

AI, 이미지 업로드, 결제 기능까지 사용하려면 아래 계열 값도 실제 환경에 맞게 설정해야 합니다.

```env
AWS_BEARER_TOKEN_BEDROCK=
AWS_REGION=
AWS_BEDROCK_MODEL_ID=
AWS_ACCESS_KEY_ID=
AWS_SECRET_ACCESS_KEY=
AWS_S3_REGION=
AWS_S3_BUCKET_NAME=
```

### 2. Docker Compose 실행

현재 `docker-compose.yml`은 기본적으로 `backend`와 `frontend`만 실행합니다. MongoDB, Elasticsearch, Redis는 주석 처리되어 있으므로 외부 인스턴스를 사용하거나 compose 파일의 주석을 해제해 로컬 컨테이너로 띄워야 합니다.

```bash
docker-compose up -d --build
```

접속 URL:

```text
Frontend: http://localhost:3000
Backend:  http://localhost:8000
API Docs: http://localhost:8000/docs
Health:   http://localhost:8000/health
```

중단:

```bash
docker-compose down
```

### 3. 개별 실행

Backend:

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Vite 개발 서버 기본 주소:

```text
http://localhost:5173
```

## 주요 화면 경로

```text
/                    홈
/products            상품 목록
/product/:productId  상품 상세
/aisearch            AI 검색
/cart                장바구니
/wishlist            찜 목록
/orders              주문 내역
/claims              클레임 이력
/reviews             내 리뷰
/mypage              마이페이지
/admin               관리자 페이지
/become-seller       판매자 등록
/add-product         상품 등록
/customer-service    고객센터
/payment/success     결제 성공
/payment/fail        결제 실패
```

## 대표 API 영역

- `/api/register`, `/api/login`, `/api/refresh`, `/api/logout`: 인증
- `/api/products`, `/api/public/products`: 상품 조회/관리
- `/api/cart`: 장바구니
- `/api/orders`: 주문
- `/api/payment`: 결제
- `/api/wishlist`: 찜
- `/api/products/{product_id}/reviews`: 리뷰
- `/api/vector/search`: 벡터 검색
- `/api/chat/stream`: AI 채팅 스트리밍
- `/api/seller/*`: 판매자 상품/주문/클레임/설정
- `/api/admin/*`: 관리자 기능

## 데이터 동기화

### MongoDB -> Elasticsearch 전체 동기화

```bash
python -m app.sync
```

Docker 컨테이너 내부에서 실행:

```bash
docker exec -it ecommerce-backend python -m app.sync
```

### 리뷰 평점/개수 부분 동기화

리뷰 작성/수정/삭제 시에는 `update_product_rating` 흐름에서 MongoDB와 Elasticsearch가 자동 동기화됩니다. 수동 보정이 필요하면 `sync_reviews`를 실행합니다.

전체 상품:

```bash
docker exec -it ecommerce-backend python -m app.sync_reviews
```

시뮬레이션:

```bash
docker exec -it ecommerce-backend python -m app.sync_reviews --dry-run
```

특정 상품:

```bash
docker exec -it ecommerce-backend python -m app.sync_reviews --product-id <MongoDB_ID>
```

배치 크기 조정:

```bash
docker exec -it ecommerce-backend python -m app.sync_reviews --batch-size 500
```

## 현재 상태 메모

- `dev` 브랜치가 최종 작업 기준 브랜치입니다.
- 마지막 커밋은 `2025-11-28 21:25:32 +09:00`, `fix: 반품배송비 수정`입니다.
- 로컬 파일 수정시간 기준 최신 코드 파일은 `frontend/src/components/admin-tabs/ClaimManagementTab.tsx`와 `backend/app/tools.py`입니다.
- Docker Compose의 MongoDB, Elasticsearch, Redis 서비스는 주석 처리되어 있습니다. 실행 환경에 따라 외부 서비스 URL을 넣거나 compose 파일을 조정해야 합니다.

## 라이선스

TBD
