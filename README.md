# ML Prediction Service
Проект развивается в рамках дисциплины «DevOps инженерия»

## Модель и интерфейс

Текущая модель — Random Forest на Digits. Запрос `POST /predict` принимает
`{"features": [...]}` с 64 значениями интенсивности пикселей изображения 8×8.
Ответ содержит класс 0–9, вероятность, версию модели и ID записи в PostgreSQL.
Значение `storage_status: unconfirmed` и пустой ID означают, что сервис
предсказания завершил расчёт, но не получил подтверждение записи.

Для локального запуска на ВМ2 подготовьте `docker/.env` по
`app/config.env.example` и выполните `docker compose -p docker -f docker/docker-compose.yml up -d --build`.
Prediction-service доступен на порту 5000. Logger-service получает запросы
на порт 5001 внутри сети Compose и единственный подключается к PostgreSQL.
На обеих службах есть `/health` и `/metrics`.
