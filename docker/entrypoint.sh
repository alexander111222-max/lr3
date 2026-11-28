#!/bin/sh
# Старт контейнера web: создать БД при первом запуске, затем запустить Apache на переднем плане.
set -e
python3 /usr/local/bin/init_db.py
exec apache2ctl -D FOREGROUND
