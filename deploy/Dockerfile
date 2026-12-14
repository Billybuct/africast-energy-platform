FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/server ./backend/server
COPY frontend/static ./frontend/static
ENV PYTHONPATH=/app/backend
RUN useradd --uid 10001 --create-home africast && mkdir -p /app/backend/data && chown africast:africast /app/backend/data
USER africast
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
