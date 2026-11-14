FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    CONCURSOS_DATA_DIR=/dados \
    CONCURSOS_HOST=0.0.0.0 \
    CONCURSOS_PORT=8000

RUN pip install --no-cache-dir uv
WORKDIR /srv/concursos

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app
COPY skill ./skill

VOLUME /dados
EXPOSE 8000
CMD ["uv", "run", "--frozen", "--no-dev", "python", "-m", "app.main"]
