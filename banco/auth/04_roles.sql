-- Privilégio mínimo. Rode uma vez, como superusuário ou dono com CREATEROLE,
-- depois do 01_schema.sql. Defina as senhas fora do script, no psql:
--   \password manga_app
--   \password manga_manutencao

BEGIN;

CREATE ROLE manga_app        LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
CREATE ROLE manga_manutencao LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;

DO $$
BEGIN
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO manga_app, manga_manutencao',
                   current_database());
END;
$$;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO manga_app, manga_manutencao;

-- Aplicação. Sem UPDATE/INSERT em "role" e sem UPDATE em "status": uma falha de
-- injeção ou de mass assignment não transforma um leitor em admin.
GRANT SELECT ON users TO manga_app;
GRANT INSERT (username, email, email_verified, password_hash) ON users TO manga_app;
GRANT UPDATE (username, email, email_verified, password_hash,
              totp_secret_enc, last_login_at) ON users TO manga_app;

GRANT SELECT, INSERT ON user_sessions TO manga_app;
GRANT UPDATE (revoked_at, last_seen_at) ON user_sessions TO manga_app;

GRANT SELECT, INSERT ON password_reset_tokens TO manga_app;
GRANT UPDATE (used_at) ON password_reset_tokens TO manga_app;

GRANT SELECT, INSERT, DELETE ON oauth_accounts TO manga_app;

-- Log só de acréscimo; o SELECT é limitado ao necessário para o limite de
-- tentativas.
GRANT INSERT ON auth_audit_log TO manga_app;
GRANT SELECT (event, ip_address, created_at) ON auth_audit_log TO manga_app;

-- Manutenção: apaga o que venceu e não tem acesso à tabela users.
GRANT SELECT, DELETE ON user_sessions, password_reset_tokens, auth_audit_log
    TO manga_manutencao;

ALTER ROLE manga_app SET statement_timeout = '5s';
ALTER ROLE manga_app SET idle_in_transaction_session_timeout = '10s';

COMMIT;
