# Albatross 예시 서비스 백엔드

공식 [FastAPI 풀스택 템플릿](https://github.com/fastapi/full-stack-fastapi-template/tree/77e550a73bb49dd2967622c5ed11bf7a49603c93)의 FastAPI 앱입니다.
React 앱은 [example-fe](https://github.com/Albatross-1/example-fe)에 있고,
이 API는 별도로 실행 중인 PostgreSQL에 연결합니다. 원본 라이선스는 [LICENSE](LICENSE)에 있습니다.

## 요청 로그

Uvicorn으로 실행하면 API가 요청을 받은 시각을 한국 시간(+09:00)으로 기록합니다. 응답을 시작할 때 요청마다 한 줄을 남깁니다.

```
127.0.0.1:5000 - - [2026-12-12 21:07:38.123+09:00] "GET /api/v1/items/ HTTP/1.1" 200 OK
```

## 로컬 실행

Python 3.14, uv, PostgreSQL을 준비합니다. PostgreSQL에 이 앱 전용 DB와 사용자를
생성합니다. `.env.example`을 `.env`로 복사하고 다음 값을 채웁니다.

- `DATABASE_URL`은 `postgresql://사용자:비밀번호@호스트:5432/DB이름` 형식입니다.
- `SECRET_KEY`는 임의로 생성한 키를 설정합니다.
- `FIRST_SUPERUSER`와 `FIRST_SUPERUSER_PASSWORD`는 최초 관리자 계정에 사용합니다.

프로젝트 루트에서 아래 명령을 실행합니다.

```sh
uv sync --locked
uv run alembic upgrade head
uv run python -m app.initial_data
uv run fastapi dev
```

API 문서 주소는 `http://localhost:8000/docs`입니다. React 앱은
`/api/v1/items/`에서 등록한 항목을 저장하고 조회합니다.

## DB 전환 중 Item 등록

`POST /api/v1/items/`를 호출할 때 등록 건마다 UUID 하나를 `Idempotency-Key` 헤더로 보냅니다.
응답을 받지 못했다면 같은 계정, 같은 키와 같은 내용으로 다시 요청하세요. API 서버가 바뀌어도
기존 Item을 돌려줍니다. 같은 키로 다른 내용을 보내면 `409`를 반환합니다.
키를 생략한 기존 클라이언트는 HTTP 요청마다 새 Item을 만듭니다.

API는 사용자 ID와 요청 키로 Item ID를 정하고 PostgreSQL 기본 키로 중복 저장을 막습니다.
기존 스키마를 그대로 씁니다. Item을 삭제하면 요청 기록도 남지 않으므로 삭제한 요청은 다시 보내지 마세요.

DB 연결이 일시적으로 끊기면 등록과 목록 조회는 새 세션으로 사용자 확인부터 한 번 더 시도합니다.
첫 시도에 이미 1초 이상 걸렸거나 재시도도 실패하면 `503`과 `Retry-After: 1`을 반환합니다.
배포할 때는 모든 API 서버가 요청 키를 처리하는지 먼저 확인한 다음 Web을 갱신하세요.

## 테스트와 배포

PR을 `main`에 병합하면 GitHub Actions가 FastAPI 빌드를 검증하고 공개 릴리스에 `example-api.tar.gz`를 올립니다.
Albatross 관리 화면에서 해당 VPC의 FastAPI 자동 배포를 켜면 관리 VM이 이 파일을 받아 가동 중인 FastAPI 서버에 적용합니다.
AWS 인증과 SSH 키는 팀원 각자의 관리 VM에 둡니다.

테스트는 데이터를 생성하고 정리하므로 `DATABASE_URL`을 전용 테스트 DB로 설정한 뒤
마이그레이션을 먼저 실행하고 `uv run pytest`를 실행합니다.

배포 시에는 환경 변수나 배포 환경의 비밀 저장소에서 값을 제공합니다. 개발 모드는
로컬 개발·테스트 환경에 사용합니다. DB 스키마와 관리자 계정 초기화는 배포 전에
한 번 수행한 뒤 각 API 노드를 8000번 포트에서 기동합니다.
