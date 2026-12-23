CREATE TABLE IF NOT EXISTS academic_http_requests (
 id CHAR(32) PRIMARY KEY, ticket_hash CHAR(64) NOT NULL, state VARCHAR(12) NOT NULL,
 payload LONGBLOB NULL, result LONGBLOB NULL, lease_token CHAR(64) NULL,
 expires_at BIGINT NOT NULL, created_at BIGINT NOT NULL,
 INDEX request_queue(state,created_at), INDEX expiry(expires_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS academic_http_workers (id VARCHAR(40) PRIMARY KEY,last_seen BIGINT NOT NULL) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS academic_http_limits (fingerprint CHAR(64) PRIMARY KEY,attempts INT NOT NULL,window_start BIGINT NOT NULL) ENGINE=InnoDB;
