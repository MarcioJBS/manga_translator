-- Queries da aplicação. NÃO rode este arquivo inteiro: cada comando é um
-- "prepared statement" com $1, $2... para o driver do backend.
--
-- Regras para o backend:
--  * Tokens: 32 bytes de um CSPRNG; o banco recebe só o SHA-256 em hex.
--  * Argon2id é calculado e verificado na aplicação, FORA das transações.
--  * E-mail e username usam ::citext; um parâmetro enviado como text faria a
--    comparação diferenciar maiúsculas.
--  * Ordem de travas: sempre a linha de users primeiro. Isso impede que um
--    login ou rotação simultâneos escapem de um reset ou "sair de todos".
--  * Isolamento READ COMMITTED (o padrão): as queries contam com ele.

-----------------------------------------------------------------------------
-- 1. CADASTRO
-----------------------------------------------------------------------------
-- $1 username, $2 email, $3 password_hash (PHC Argon2id)
-- role e status usam o DEFAULT; a role da aplicação nem consegue informá-los.
BEGIN;
INSERT INTO users (username, email, password_hash)
VALUES ($1::citext, $2::citext, $3)
RETURNING id, username, email, role;
COMMIT;
-- Erro 23505 (duplicado): responda de forma genérica para não revelar e-mails.

-- 1b. Cadastro via OAuth (sem senha)
-- $1 username, $2 email, $3 e-mail verificado pelo provedor?, $4 provider,
-- $5 provider_user_id
-- Se o e-mail já existir, NÃO vincule sozinho: peça login na conta antes.
BEGIN;
WITH u AS (
    INSERT INTO users (username, email, email_verified)
    VALUES ($1::citext, $2::citext, $3)
    RETURNING id
)
INSERT INTO oauth_accounts (user_id, provider, provider_user_id)
SELECT id, $4, $5 FROM u
RETURNING user_id;
COMMIT;

-----------------------------------------------------------------------------
-- 2. LOGIN
-----------------------------------------------------------------------------
-- 2a. Busca as credenciais. $1 email
-- Se não houver linha, verifique um hash fictício mesmo assim (tempo igual).
SELECT id, password_hash, status, totp_secret_enc
FROM users
WHERE email = $1::citext;

-- 2b. Limite de tentativas (antes do Argon2). $1 ip
SELECT count(*)
FROM auth_audit_log
WHERE event = 'login_fail'
  AND ip_address = $1
  AND created_at > now() - interval '15 minutes';

-- 2c. Falha. $1 user_id (ou NULL), $2 ip, $3 user_agent
INSERT INTO auth_audit_log (user_id, event, ip_address, user_agent)
VALUES ($1, 'login_fail', $2, left($3, 512));

-- 2d. Sucesso (senha e 2FA já conferidos).
-- $1 user_id, $2 password_hash que foi verificado, $3 token_hash, $4 ip,
-- $5 user_agent
-- O UPDATE revalida status e hash sob trava: se a senha foi trocada no meio
-- do caminho, nada é criado (0 linhas = login recusado).
BEGIN;
WITH u AS (
    UPDATE users
    SET last_login_at = now()
    WHERE id = $1 AND status = 'active' AND password_hash = $2
    RETURNING id
), s AS (
    INSERT INTO user_sessions (user_id, token_hash, ip_address, user_agent, expires_at)
    SELECT id, $3, $4, left($5, 512), now() + interval '7 days' FROM u
    RETURNING id, user_id, expires_at
), a AS (
    INSERT INTO auth_audit_log (user_id, event, ip_address, user_agent)
    SELECT user_id, 'login_ok', $4, left($5, 512) FROM s
)
SELECT id, expires_at FROM s;
COMMIT;

-- 2e. Sucesso via OAuth (depois de validar o retorno do provedor).
-- $1 provider, $2 provider_user_id, $3 token_hash, $4 ip, $5 user_agent
BEGIN;
WITH u AS (
    UPDATE users
    SET last_login_at = now()
    FROM oauth_accounts o
    WHERE o.provider = $1 AND o.provider_user_id = $2
      AND users.id = o.user_id AND users.status = 'active'
    RETURNING users.id
), s AS (
    INSERT INTO user_sessions (user_id, token_hash, ip_address, user_agent, expires_at)
    SELECT id, $3, $4, left($5, 512), now() + interval '7 days' FROM u
    RETURNING id, user_id, expires_at
), a AS (
    INSERT INTO auth_audit_log (user_id, event, ip_address, user_agent)
    SELECT user_id, 'login_ok', $4, left($5, 512) FROM s
)
SELECT id, expires_at FROM s;
COMMIT;

-- 2f. Validação da sessão a cada requisição. $1 token_hash
-- Expira em 7 dias no máximo, ou após 3 dias sem uso.
SELECT s.id AS session_id, u.id AS user_id, u.username, u.role
FROM user_sessions s
JOIN users u ON u.id = s.user_id
WHERE s.token_hash = $1
  AND s.revoked_at IS NULL
  AND s.expires_at > now()
  AND s.last_seen_at > now() - interval '3 days'
  AND u.status = 'active';

-- 2g. Marca uso, no máximo uma escrita por minuto. $1 session_id
UPDATE user_sessions
SET last_seen_at = now()
WHERE id = $1 AND revoked_at IS NULL
  AND last_seen_at < now() - interval '1 minute';

-----------------------------------------------------------------------------
-- 3. ROTAÇÃO E REVOGAÇÃO
-----------------------------------------------------------------------------
-- 3a. Rotação (após elevar privilégio ou periodicamente).
-- $1 token_hash atual, $2 token_hash novo, $3 ip, $4 user_agent
-- A expiração absoluta é herdada: rotacionar não prolonga a sessão.
BEGIN;
SELECT u.id
FROM users u
JOIN user_sessions s ON s.user_id = u.id
WHERE s.token_hash = $1
FOR NO KEY UPDATE OF u;

WITH antiga AS (
    UPDATE user_sessions s
    SET revoked_at = now()
    FROM users u
    WHERE s.token_hash = $1
      AND s.revoked_at IS NULL
      AND s.expires_at > now()
      AND s.last_seen_at > now() - interval '3 days'
      AND u.id = s.user_id AND u.status = 'active'
    RETURNING s.user_id, s.expires_at
)
INSERT INTO user_sessions (user_id, token_hash, ip_address, user_agent, expires_at)
SELECT user_id, $2, $3, left($4, 512), expires_at FROM antiga
RETURNING id, expires_at;
COMMIT;

-- 3b. Logout. $1 token_hash, $2 ip, $3 user_agent
BEGIN;
WITH r AS (
    UPDATE user_sessions
    SET revoked_at = now()
    WHERE token_hash = $1 AND revoked_at IS NULL
    RETURNING user_id
)
INSERT INTO auth_audit_log (user_id, event, ip_address, user_agent)
SELECT user_id, 'logout', $2, left($3, 512) FROM r;
COMMIT;

-- 3c. Logout de todos os dispositivos. $1 user_id, $2 ip, $3 user_agent
-- $1 vem da sessão já validada (2f), NUNCA do corpo da requisição.
BEGIN;
SELECT id FROM users WHERE id = $1 FOR NO KEY UPDATE;

UPDATE user_sessions
SET revoked_at = now()
WHERE user_id = $1 AND revoked_at IS NULL;

INSERT INTO auth_audit_log (user_id, event, ip_address, user_agent)
VALUES ($1, 'logout', $2, left($3, 512));
COMMIT;

-----------------------------------------------------------------------------
-- 4. PEDIDO DE RESET DE SENHA
-----------------------------------------------------------------------------
-- $1 email, $2 token_hash, $3 ip, $4 user_agent
-- Responda SEMPRE a mesma mensagem e envie o e-mail em segundo plano.
-- Limite a frequência por IP e por e-mail na aplicação.
BEGIN;
SELECT id FROM users
WHERE email = $1::citext AND status = 'active'
FOR NO KEY UPDATE;

UPDATE password_reset_tokens t
SET used_at = now()
FROM users u
WHERE t.user_id = u.id
  AND u.email = $1::citext
  AND t.used_at IS NULL;

WITH novo AS (
    INSERT INTO password_reset_tokens (user_id, token_hash, expires_at, request_ip)
    SELECT id, $2, now() + interval '30 minutes', $3
    FROM users
    WHERE email = $1::citext AND status = 'active'
    RETURNING user_id
), a AS (
    INSERT INTO auth_audit_log (user_id, event, ip_address, user_agent)
    VALUES ((SELECT user_id FROM novo), 'reset_req', $3, left($4, 512))
)
SELECT user_id FROM novo;  -- com linha: enviar o e-mail
COMMIT;

-----------------------------------------------------------------------------
-- 5. CONSUMO DO TOKEN DE RESET
-----------------------------------------------------------------------------
-- 5a. Confere antes de gastar CPU com Argon2. $1 token_hash
SELECT 1
FROM password_reset_tokens
WHERE token_hash = $1 AND used_at IS NULL AND expires_at > now();

-- 5b. $1 token_hash, $2 novo password_hash, $3 ip, $4 user_agent
-- Uso único mesmo com duas requisições simultâneas. 0 linhas = token inválido.
-- O 2FA continua valendo: o reset não cria sessão nem apaga o segredo TOTP.
BEGIN;
SELECT u.id
FROM users u
JOIN password_reset_tokens t ON t.user_id = u.id
WHERE t.token_hash = $1
FOR NO KEY UPDATE OF u;

WITH tk AS (
    UPDATE password_reset_tokens t
    SET used_at = now()
    FROM users u
    WHERE t.token_hash = $1
      AND t.used_at IS NULL
      AND t.expires_at > now()
      AND u.id = t.user_id AND u.status = 'active'
    RETURNING t.user_id, u.email_verified AS ja_verificado
), senha AS (
    UPDATE users u
    SET password_hash = $2, email_verified = true
    FROM tk
    WHERE u.id = tk.user_id
    RETURNING u.id
), sessoes AS (
    UPDATE user_sessions s
    SET revoked_at = now()
    FROM senha
    WHERE s.user_id = senha.id AND s.revoked_at IS NULL
), vinculos AS (
    -- Contra "sequestro antecipado": se o e-mail nunca foi verificado, quem
    -- criou a conta pode não ser o dono dele; remove os logins sociais.
    DELETE FROM oauth_accounts o
    USING tk
    WHERE o.user_id = tk.user_id AND NOT tk.ja_verificado
), evento AS (
    INSERT INTO auth_audit_log (user_id, event, ip_address, user_agent)
    SELECT id, 'reset_ok', $3, left($4, 512) FROM senha
)
SELECT id FROM senha;
COMMIT;
