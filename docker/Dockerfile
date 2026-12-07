FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MODEL_PATH=/srv/ml-service/model/model.pkl
WORKDIR /srv/ml-service

COPY app/requirements.txt app/requirements.txt
RUN pip install --no-cache-dir -r app/requirements.txt

COPY model/train.py model/load_model.py model/
RUN python -m model.train
COPY app/app.py app/app.py

USER 10001:10001
EXPOSE 5000
CMD ["python", "-m", "app.app"]
