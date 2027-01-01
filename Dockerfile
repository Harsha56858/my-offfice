FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core fonts-noto-core \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ./
COPY agents ./agents
COPY static ./static
RUN useradd --create-home team && mkdir data && chown -R team /app
USER team
# Online it must be reachable from outside, so it also needs APP_PASSWORD (it will not start without one).
ENV HOST=0.0.0.0 PORT=8765 PYTHONUNBUFFERED=1
EXPOSE 8765
CMD ["python", "app.py"]
