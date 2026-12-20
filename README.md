# Эпизод 79 — контроль заявок с сайта

Самохостинг без подписки на платформу мониторинга: Docker Compose, n8n, PostgreSQL, Python/Playwright, проверка SMTP и контрольного ящика. Demo Mailpit, опционально Cloudflare Tunnel, IMAP и Telegram.

Сначала QUICKSTART.md и Инструкция.txt, затем отдельный тестовый VPS. 29 локальных тестов прошли, включая HTTP loopback и логику отказов. Боевой Docker, Python Playwright, PostgreSQL, Mailpit, n8n, Telegram, Cloudflare Tunnel и реальный SMTP не запускались. Проверка на собственном тестовом сайте обязательна.

Тесты подписываются сервером и изолируются от CRM/аналитики, SMTP и доставленное письмо сверяются по уникальному ID. Копии 3-2-1. VPS и почта могут стоить денег.

git clone https://github.com/Kavilucky/ep79-silent-form-drop-3d

Канал: @ByteAutomate_AI. Вопросы и внедрение под ключ: @konstantin_100.
VPS: Timeweb Cloud https://timeweb.cloud/r/nf413716 (ПАРТНЁРСКАЯ ССЫЛКА: автор получает вознаграждение; условия проверяйте при заказе).
