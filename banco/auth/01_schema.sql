-- Autenticação, sessões e recuperação de senha (PostgreSQL 14+).
-- Rode como o DONO do banco, nunca como a role da aplicação:
--   psql -v ON_ERROR_STOP=1 -d mangas -f 01_schema.sql

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;  -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS citext;    -- comparação sem diferenciar maiúsculas

CREATE TABLE users (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    -- citext: impede que "Admin" e "admin" sejam contas diferentes.
    -- O conjunto de caracteres restrito evita homógrafos Unicode.
    username        citext      NOT NULL UNIQUE
                    CHECK (username::text ~ '^[A-Za-z0-9_]{3,32}$'),
    email           citext      NOT NULL UNIQUE
                    CHECK (length(email::text) <= 254 AND position('@' IN email::text) > 1),
    email_verified  boolean     NOT NULL DEFAULT false,
    -- NULL = conta só com OAuth. O CHECK barra senha em texto puro por engano.
    password_hash   text        CHECK (password_hash LIKE '$argon2id$%'),
    role            text        NOT NULL DEFAULT 'reader'
                    CHECK (role IN ('reader', 'uploader', 'moderator', 'admin')),
    status          text        NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'suspended', 'deleted')),
    totp_secret_enc bytea,      -- cifrado pela aplicação; a chave não fica no banco
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    last_login_at   timestamptz
);

CREATE FUNCTION set_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

CREATE TRIGGER users_set_updated_at
    BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION set_updated_at();

CREATE TABLE user_sessions (
    id           uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      uuid        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    -- SHA-256 hex do token opaco (32 bytes aleatórios). O token em si só existe
    -- no cookie HttpOnly + Secure + SameSite.
    token_hash   char(64)    NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    ip_address   inet,
    user_agent   text        CHECK (length(user_agent) <= 512),
    expires_at   timestamptz NOT NULL,
    revoked_at   timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX user_sessions_ativas_idx
    ON user_sessions (user_id, expires_at) WHERE revoked_at IS NULL;
CREATE INDEX user_sessions_user_idx ON user_sessions (user_id);       -- ON DELETE CASCADE
CREATE INDEX user_sessions_expira_idx ON user_sessions (expires_at);  -- limpeza

CREATE TABLE password_reset_tokens (
    id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    uuid        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    token_hash char(64)    NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    expires_at timestamptz NOT NULL,
    used_at    timestamptz,  -- preenchido ao usar OU ao ser substituído por outro pedido
    request_ip inet,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- UNIQUE: no máximo um token pendente por usuário, garantido pelo próprio banco.
CREATE UNIQUE INDEX password_reset_pendente_idx
    ON password_reset_tokens (user_id) WHERE used_at IS NULL;
CREATE INDEX password_reset_user_idx ON password_reset_tokens (user_id);
CREATE INDEX password_reset_expira_idx ON password_reset_tokens (expires_at);

CREATE TABLE oauth_accounts (
    id               uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          uuid        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    provider         text        NOT NULL CHECK (provider IN ('google', 'discord', 'github')),
    -- ID estável do provedor ("sub" no Google), nunca o e-mail.
    provider_user_id text        NOT NULL CHECK (length(provider_user_id) BETWEEN 1 AND 255),
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (provider, provider_user_id),
    UNIQUE (user_id, provider)
);

CREATE TABLE auth_audit_log (
    id         bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id    uuid        REFERENCES users (id) ON DELETE SET NULL,
    event      text        NOT NULL
               CHECK (event IN ('login_ok', 'login_fail', 'logout', 'reset_req', 'reset_ok')),
    ip_address inet,
    user_agent text        CHECK (length(user_agent) <= 512),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX auth_audit_user_idx ON auth_audit_log (user_id, created_at DESC);
CREATE INDEX auth_audit_data_idx ON auth_audit_log (created_at);
-- Para limitar tentativas por IP.
CREATE INDEX auth_audit_falhas_idx
    ON auth_audit_log (ip_address, created_at DESC) WHERE event = 'login_fail';

COMMIT;
