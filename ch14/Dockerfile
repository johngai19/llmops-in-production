FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY shared ./shared
COPY ch01 ./ch01
COPY ch14 ./ch14
CMD ["python", "ch14/env_app.py"]
