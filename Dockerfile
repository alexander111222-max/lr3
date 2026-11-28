# Образ CGI-сервиса АИС «Гостиница»: Apache 2.4 (mod_cgid) + Python 3.13 + psycopg 3.
# Собирается и запускается вместе с PostgreSQL командой:  docker compose up --build
FROM python:3.13-slim-bookworm

ENV LANG=C.UTF-8 \
    TZ=Europe/Moscow \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOTEL_CONFIG=/etc/hotel/config.ini

# системное ПО: web-сервер Apache и часовой пояс
RUN apt-get update \
 && apt-get install -y --no-install-recommends apache2 tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && a2enmod cgid \
 && a2dissite 000-default

# драйвер PostgreSQL для Python
RUN pip install --no-cache-dir "psycopg[binary]>=3.2"

# код приложения (лишнее отсекает .dockerignore)
WORKDIR /var/www/hotel
COPY app ./app
COPY cgi-bin ./cgi-bin
COPY www ./www
COPY db ./db
COPY server ./server

# сценарии из Windows приходят с окончаниями строк CRLF — приводим к LF;
# первая строка CGI-сценариев указывает интерпретатор Python внутри образа
RUN find app cgi-bin db server -name "*.py" -exec sed -i 's/\r$//' {} + \
 && sed -i '1s|.*|#!/usr/local/bin/python3|' cgi-bin/*.py \
 && chmod 755 cgi-bin/*.py \
 && chown -R root:www-data /var/www/hotel

# конфигурация: виртуальный хост Apache и файл с паролями ролей БД (вне DocumentRoot)
COPY docker/apache-hotel.conf /etc/apache2/sites-available/hotel.conf
COPY docker/config.ini /etc/hotel/config.ini
COPY docker/entrypoint.sh docker/init_db.py /usr/local/bin/
RUN sed -i 's/\r$//' /etc/apache2/sites-available/hotel.conf /etc/hotel/config.ini \
        /usr/local/bin/entrypoint.sh /usr/local/bin/init_db.py \
 && chmod 755 /usr/local/bin/entrypoint.sh \
 && chown root:www-data /etc/hotel/config.ini && chmod 640 /etc/hotel/config.ini \
 && a2ensite hotel \
 && echo "ServerName localhost" >> /etc/apache2/apache2.conf

EXPOSE 80
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
