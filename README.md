# game-translator

실행 중인 게임 화면의 텍스트를 읽어 번역하고, 번역문을 게임 앞에 띄우거나 원문 위에 덧씌워 주는 Windows 프로그램입니다.

현재는 개발 환경만 구성된 상태이며, 번역 기능은 아직 없습니다.

## 실행

```bash
uv sync
uv run game-translator
```

## 검사

```bash
uv run ruff format --check .
uv run ruff check .
uv run pytest
```
