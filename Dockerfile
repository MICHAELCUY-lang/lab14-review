FROM python:3.12-slim
RUN pip install --no-cache-dir psycopg[binary]==3.2.10
WORKDIR /srv
COPY app/ app/
USER 10001:10001
EXPOSE 8080
CMD ["python", "-u", "app/server.py"]
