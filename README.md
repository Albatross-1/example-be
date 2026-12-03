# Albatross 예시 서비스 백엔드

공식 [FastAPI 풀스택 템플릿](https://github.com/fastapi/full-stack-fastapi-template/tree/77e550a73bb49dd2967622c5ed11bf7a49603c93)의 FastAPI 앱입니다.
React 앱은 [example-fe](https://github.com/Albatross-1/example-fe)에 있고,
이 API는 별도로 실행 중인 PostgreSQL에 연결합니다. 원본 라이선스는 [LICENSE](LICENSE)에 있습니다.

## 로컬 실행

Python 3.14, uv, PostgreSQL을 준비합니다. PostgreSQL에 이 앱 전용 DB와 사용자를
생성합니다. `.env.example`을 `.env`로 복사하고 다음 값을 채웁니다.

- `DATABASE_URL`은 `postgresql://사용자:비밀번호@호스트:5432/DB이름` 형식입니다.
- Patroni를 쓰는 AWS 스택에서는 사설 `db-writer.*` 주소를 사용하고 `DATABASE_REQUIRE_WRITER=true`를 설정합니다. 이 모드에서는 연결 풀이 읽기 전용으로 전환된 연결을 폐기합니다. ALB의 `/api/v1/utils/db-readiness/`는 앱 테이블을 읽을 수 있는 쓰기 노드에 연결된 경우에만 200을 반환합니다.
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

## 테스트와 배포

GitHub Actions로 API를 갱신하려면 `main`에 푸시합니다. 검증을 통과한 API 소스와 `uv.lock`은 비공개 GitHub 릴리스에 커밋별로 저장됩니다. 새 스택의 API EC2는 해당 파일의 SHA-256을 확인한 뒤 잠금 파일대로 의존성을 설치합니다.

테스트는 데이터를 생성하고 정리하므로 `DATABASE_URL`을 전용 테스트 DB로 설정한 뒤
마이그레이션을 먼저 실행하고 `uv run pytest`를 실행합니다.

배포 시에는 환경 변수나 배포 환경의 비밀 저장소에서 값을 제공합니다. 개발 모드는
로컬 개발·테스트 환경에 사용합니다. DB 스키마와 관리자 계정 초기화는 배포 전에
한 번 수행한 뒤 각 API 노드를 8000번 포트에서 기동합니다.
