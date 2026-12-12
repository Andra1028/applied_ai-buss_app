FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY static ./static
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app DATA_DIR=/data
CMD ["python", "-m", "app.web"]
