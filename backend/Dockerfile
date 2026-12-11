FROM python:3.11-slim

WORKDIR /app

# Install system dependencies including logrotate
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    logrotate \
    sudo \
    tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN --mount=type=cache,target=/root/.cache/pip pip install -r requirements.txt

COPY . .

# Copy entrypoint script
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8000

ENTRYPOINT ["/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
