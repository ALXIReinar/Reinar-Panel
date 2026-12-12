FROM python:3.12-slim AS builder

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN pip install --no-cache-dir \
    'flatten-json==0.1.14' \
    'jmespath==1.1.0' \
    'orjson==3.11.9' \
    'PyYAML==6.0.3' \
    'cryptography==46.0.3'

FROM python:3.12-slim AS runtime

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY __init__.py ast_validator.py client.py compiler.py execution.py process_limits.py protocol.py relay.py server.py worker.py /app/template_runner/

RUN install -d -o 10001 -g 10001 -m 0755 /run/reinar-template

ENV PATH="/opt/venv/bin:$PATH"
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
USER 10001:10001

ENTRYPOINT ["python", "-m", "template_runner.server", "--socket", "/run/reinar-template/runner.sock", "--socket-mode", "0666"]
