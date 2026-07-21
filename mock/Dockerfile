FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY server.py add_pr.py ./
EXPOSE 7990
CMD ["python", "server.py"]
