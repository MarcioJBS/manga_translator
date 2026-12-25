-- Limpeza periódica (ex.: de hora em hora, via cron ou pg_cron), com a role de
-- manutenção:
--   psql -v ON_ERROR_STOP=1 -U manga_manutencao -d mangas -f 03_manutencao.sql

BEGIN;

DELETE FROM user_sessions
WHERE expires_at < now()
   OR revoked_at IS NOT NULL;

DELETE FROM password_reset_tokens
WHERE expires_at < now() - interval '1 day'
   OR used_at < now() - interval '1 day';

-- Retenção do log: ele guarda IPs (dado pessoal). Ajuste à sua política.
DELETE FROM auth_audit_log
WHERE created_at < now() - interval '180 days';

COMMIT;
