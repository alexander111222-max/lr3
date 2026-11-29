FROM python:3.13

RUN apt-get update && apt-get install -y apache2 && a2enmod cgid

WORKDIR /app

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

COPY docker/apache-hotel.conf /etc/apache2/sites-available/000-default.conf

CMD python docker/init_db.py && apache2ctl -D FOREGROUND
