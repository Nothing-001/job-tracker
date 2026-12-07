FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Run as an unprivileged user; uploaded PDFs go to /app/data (a volume in docker-compose).
RUN useradd --create-home --uid 10001 app && mkdir -p /app/data && chown app /app/data
USER app
EXPOSE 8000
# Only the nginx container can reach this port in docker-compose, so its X-Forwarded-For is trusted: rate limits
# then see each visitor's address instead of nginx's. Don't publish port 8000 directly with this setting.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
