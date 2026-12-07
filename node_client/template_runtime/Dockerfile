FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir 'flatten-json==0.1.14' 'jmespath==1.1.0' 'orjson==3.11.9' 'PyYAML==6.0.3' 'cryptography==46.0.3'
COPY template_runtime/*.py /app/node_client/template_runtime/
COPY api/sandbox/compiler.py api/sandbox/ast_validator.py /app/node_client/api/sandbox/

RUN install -d -o 10001 -g 10001 -m 0755 /run/reinar-template

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
USER 10001:10001

ENTRYPOINT ["python", "-m", "node_client.template_runtime.server", "--socket", "/run/reinar-template/runner.sock", "--socket-mode", "0666"]
