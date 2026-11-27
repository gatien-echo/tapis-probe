FROM python:3.12-slim

WORKDIR /app
COPY app.py .
COPY files ./files

ENV PORT=8000
ENV PYTHONUNBUFFERED=1
EXPOSE 8000

CMD ["python", "app.py"]
