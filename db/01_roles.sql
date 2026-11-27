-- =====================================================================
-- АИС «Гостиница». Скрипт 01: роли СУБД
-- Выполняется суперпользователем в БД postgres (скриптом db/deploy.py).
-- Пароли подставляются deploy.py из config.ini вместо {{...}}.
--
-- Модель ролей:
--   hotel_owner      NOLOGIN  владелец схемы и всех объектов БД
--   hotel_admins     NOLOGIN  группа администраторов БД (полные права, DDL)
--   hotel_operators  NOLOGIN  группа прикладных пользователей (CGI-сервис):
--                             чтение данных + изменение ТОЛЬКО через хранимые функции
--   hotel_readers    NOLOGIN  группа аналитиков: только отчёты, без персональных данных
--   hotel_dba        LOGIN    администратор БД         -> hotel_admins
--   hotel_web        LOGIN    учётная запись CGI-сервиса -> hotel_operators
--   hotel_analyst    LOGIN    менеджер/отчёты           -> hotel_readers
--   hotel_guests     NOLOGIN  группа публичного сайта: только функции гостевого портала
--   hotel_public     LOGIN    учётная запись CGI публичного сайта -> hotel_guests
-- =====================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_owner') THEN
        CREATE ROLE hotel_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_admins') THEN
        CREATE ROLE hotel_admins NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_operators') THEN
        CREATE ROLE hotel_operators NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_readers') THEN
        CREATE ROLE hotel_readers NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_guests') THEN
        CREATE ROLE hotel_guests NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_public') THEN
        CREATE ROLE hotel_public LOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_dba') THEN
        CREATE ROLE hotel_dba LOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_web') THEN
        CREATE ROLE hotel_web LOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hotel_analyst') THEN
        CREATE ROLE hotel_analyst LOGIN;
    END IF;
END
$$;

-- Пароли хранятся в виде SCRAM-SHA-256 (password_encryption по умолчанию в PG 14+)
SET password_encryption = 'scram-sha-256';
ALTER ROLE hotel_dba     LOGIN PASSWORD '{{DBA_PASSWORD}}'     CONNECTION LIMIT 5  NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER ROLE hotel_web     LOGIN PASSWORD '{{WEB_PASSWORD}}'     CONNECTION LIMIT 30 NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER ROLE hotel_analyst LOGIN PASSWORD '{{ANALYST_PASSWORD}}' CONNECTION LIMIT 5  NOSUPERUSER NOCREATEDB NOCREATEROLE;
ALTER ROLE hotel_public  LOGIN PASSWORD '{{PUBLIC_PASSWORD}}'  CONNECTION LIMIT 50 NOSUPERUSER NOCREATEDB NOCREATEROLE;

-- Членство в группах
GRANT hotel_owner     TO hotel_admins;   -- администраторы БД действуют от имени владельца объектов
GRANT hotel_admins    TO hotel_dba;
GRANT hotel_operators TO hotel_web;
GRANT hotel_readers   TO hotel_analyst;
GRANT hotel_guests    TO hotel_public;

-- Параметры сеансов
ALTER ROLE hotel_web     SET search_path = hotel, public;
ALTER ROLE hotel_analyst SET search_path = hotel, public;
ALTER ROLE hotel_dba     SET search_path = hotel, public;
ALTER ROLE hotel_public  SET search_path = hotel, public;
ALTER ROLE hotel_public  SET statement_timeout = '5s';
ALTER ROLE hotel_web     SET statement_timeout = '5s';      -- CGI-запрос не должен «висеть»
ALTER ROLE hotel_analyst SET statement_timeout = '30s';     -- отчёты могут считаться дольше
ALTER ROLE hotel_analyst SET default_transaction_read_only = on;
