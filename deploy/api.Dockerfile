FROM python:3.12-slim-bookworm@sha256:935c3c5b12357a7e10caa9c1e6ca5692344d97cf229832ef584be2cec9fc03df

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY deploy/requirements.lock ./
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-deps --only-binary=:all: -r requirements.lock && pip check
RUN useradd --uid 10001 --no-create-home pilot && install -d -o pilot -g pilot /app/artifacts
COPY corpus/ corpus/
USER pilot
CMD ["python", "-m", "uvicorn", "corpus.api:app", "--host", "0.0.0.0", "--no-access-log"]
