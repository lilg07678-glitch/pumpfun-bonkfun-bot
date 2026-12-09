FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir websockets==15.0.1
COPY worker.py market_stream.py parallel_demo.py /app/
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER 65534:65534
ENTRYPOINT ["python", "/app/worker.py"]
