# Мультиорендна CRM-система для малого бізнесу з конфігурованою моделлю даних

Програмний продукт виконано відповідно до проєктної документації (ЛР №1–№10, ФІКТ ДУ «Житомирська політехніка», гр. ІПЗ-23-2) та правок наукового керівника.

## Архітектура та наукова новизна
1. **Адаптивне зберігання атрибутів (`backend/app/services/adaptive_storage.py`)**:
   - Кожен орендар (`Tenant`) визначає власні поля форми бронювання (`CustomFieldDefinition`) — наприклад, `car_brand` для СТО або `haircut_style` для барбершопу.
   - Нові поля стартують у колонці `bookings.custom_attributes` (`JSONB` з індексом `GIN`).
   - Під час побудови звітів (`DynamicReportBuilder`) система збирає телеметрію звернень (`FieldUsageMetric`). Коли поле стає «гарячим» (`total_reads_24h >= 50`), рушій у фоні без простою (`Zero-Downtime DDL`: подвійний запис -> `ADD COLUMN` -> батчевий бекфіл по 1000 рядків із `FOR UPDATE SKIP LOCKED` -> створення B-Tree індексу -> перемикання читання) переносить його у фізичну індексовану колонку `cf_<tenant>_<key>`.
   - Холодні поля автоматично «охолоджуються» назад у `JSONB`.
2. **Конструктор динамічних звітів (`backend/app/services/report_builder.py`)**:
   - Генерує агрегаційні запити (`GROUP BY`, фільтрація, сортування) за будь-яким кастомним полем, формуючи природний профіль навантаження для адаптивного зберігання.
3. **Гібридне прогнозування доходу (`backend/ml/revenue_forecaster.py`)**:
   - Реалізує формулу: `Прогноз = Підтверджені_записи * (1 - p_неявки) + GradientBoosting(день_тижня, сезонність, свята)`.
   - Містить генератор синтетичних даних (`SyntheticCRMDataGenerator`) та бенчмарк порівняння `MAPE` проти базових моделей («як минулого тижня» та «чистий часовий ряд»).
4. **Онлайн-бронювання та платіжні шлюзи (`backend/app/services/booking_payment_service.py`)**:
   - Повна реалізація скінченного автомата станів `Booking` (`PENDING -> CONFIRMED -> IN_PROGRESS -> COMPLETED / CANCELLED / NO_SHOW`), автоматичного підбору вільного майстра та інтеграції з **LiqPay** і **WayForPay** (Sandbox + Webhook).

## Швидкий запуск (Docker Compose)
```bash
docker compose up --build
```
- **Вебінтерфейс (React)**: http://localhost:5173
- **REST API та Swagger документація (FastAPI)**: http://localhost:8000/docs
- **База даних PostgreSQL 16**: `localhost:5432` (БД: `multitenant_crm`, користувач: `crm_admin`, пароль: `crm_secret_password`)

## Запуск експерименту для розділу тестування курсової роботи
```bash
python backend/ml/benchmark_experiment.py
pytest backend/tests/test_crm_core.py
```
