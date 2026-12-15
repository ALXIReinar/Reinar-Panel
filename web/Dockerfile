FROM python:3.12-slim AS builder

COPY requirements.txt ./requirements.txt

RUN pip3 install --no-cache-dir --user -r requirements.txt


FROM python:3.12-slim AS app

RUN groupadd -r appuser && useradd -r -m -g  appuser appuser -d /home/appuser

WORKDIR /app

COPY --from=builder /root/.local /home/appuser/.local
COPY --chown=appuser:appuser . /app/web/

RUN chown -R appuser:appuser /home/appuser /app

ENV PATH=/home/appuser/.local/bin:$PATH
ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

USER appuser


CMD ["python", "-m", "web.main"]


FROM app AS with-template-client

COPY --from=template_code /__init__.py /client.py /protocol.py /link.py /app/template_runner/


FROM with-template-client AS with-template-runner

COPY --from=template_code /ast_validator.py /compiler.py /execution.py /process_limits.py /relay.py /server.py /worker.py /app/template_runner/


# По умолчанию образ используется также тестовыми миграциями и сидом.
FROM app AS migrations
