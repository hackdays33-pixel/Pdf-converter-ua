# PDF Converter Site (Україна)

Повноцінний сайт для України: PDF ↔ Word + OCR, реєстрація, free/pro тарифи.

## Можливості
- PDF → Word (з OCR, підтримка української)
- Word → PDF
- PDF → Текст
- Реєстрація / вхід
- Free: 3 конвертації/день
- Pro: безліміт (демо-апгрейд, 149 ₴/міс)

## SEO
Оптимізовано під запити «pdf у word», «pdf в word», «конвертер pdf у word», «конвертувати pdf у word онлайн».

## Запуск локально
```bash
pip install -r requirements.txt
# + tesseract (ukr+eng), libreoffice, poppler
python main.py
```

## Деплой через GitHub на Render / Railway

1. Залийте репозиторій на GitHub.
2. На Render.com: New → Web Service → Connect GitHub repo.
3. Виберіть Dockerfile.
4. Environment: `SECRET_KEY=довгий_випадковий_ключ`
5. Deploy.

Для оплати в Україні рекомендую LiqPay, Fondy або WayForPay.

## Примітки
- Для продакшену замініть users.json на нормальну БД (PostgreSQL).
- Додайте реальну оплату.
- Увімкніть HTTPS.
- Файли краще чистити cron'ом.
