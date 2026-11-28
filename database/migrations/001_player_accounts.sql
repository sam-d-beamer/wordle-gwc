SET NOCOUNT ON;
SET XACT_ABORT ON;

IF DB_NAME() IN (N'master', N'model', N'msdb', N'tempdb')
    THROW 50001, 'Connect to the application database before running this migration.', 1;

BEGIN TRY
    BEGIN TRANSACTION;

    DECLARE @lock_result int;
    EXEC @lock_result = sys.sp_getapplock
        @Resource = N'wordle-gwc-schema-migrations',
        @LockMode = 'Exclusive',
        @LockOwner = 'Transaction',
        @LockTimeout = 10000;

    IF @lock_result < 0
        THROW 50002, 'Could not acquire the schema migration lock.', 1;

    IF OBJECT_ID(N'dbo.schema_migrations', N'U') IS NULL
    BEGIN
        CREATE TABLE dbo.schema_migrations (
            version varchar(80) NOT NULL CONSTRAINT pk_schema_migrations PRIMARY KEY,
            applied_at datetime2(3) NOT NULL CONSTRAINT df_schema_migrations_applied_at DEFAULT SYSUTCDATETIME()
        );
    END;

    IF EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '001_player_accounts')
    BEGIN
        COMMIT TRANSACTION;
        PRINT '001_player_accounts already applied.';
        RETURN;
    END;

    CREATE TABLE dbo.players (
        id uniqueidentifier NOT NULL CONSTRAINT df_players_id DEFAULT NEWID(),
        display_name nvarchar(80) NOT NULL,
        created_at datetime2(3) NOT NULL CONSTRAINT df_players_created_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT pk_players PRIMARY KEY (id),
        CONSTRAINT ck_players_display_name CHECK (LEN(TRIM(display_name)) > 0)
    );

    CREATE TABLE dbo.player_identities (
        player_id uniqueidentifier NOT NULL,
        provider varchar(32) COLLATE Latin1_General_100_BIN2 NOT NULL,
        provider_user_id varchar(255) COLLATE Latin1_General_100_BIN2 NOT NULL,
        created_at datetime2(3) NOT NULL CONSTRAINT df_player_identities_created_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT pk_player_identities PRIMARY KEY (provider, provider_user_id),
        CONSTRAINT fk_player_identities_player FOREIGN KEY (player_id) REFERENCES dbo.players (id) ON DELETE CASCADE
    );

    CREATE INDEX ix_player_identities_player ON dbo.player_identities (player_id);

    CREATE TABLE dbo.player_sessions (
        token_hash binary(32) NOT NULL,
        player_id uniqueidentifier NOT NULL,
        created_at datetime2(3) NOT NULL CONSTRAINT df_player_sessions_created_at DEFAULT SYSUTCDATETIME(),
        expires_at datetime2(3) NOT NULL,
        CONSTRAINT pk_player_sessions PRIMARY KEY (token_hash),
        CONSTRAINT fk_player_sessions_player FOREIGN KEY (player_id) REFERENCES dbo.players (id) ON DELETE CASCADE,
        CONSTRAINT ck_player_sessions_expiry CHECK (expires_at > created_at)
    );

    CREATE INDEX ix_player_sessions_player ON dbo.player_sessions (player_id);
    CREATE INDEX ix_player_sessions_expiry ON dbo.player_sessions (expires_at);

    CREATE TABLE dbo.oauth_login_requests (
        state_hash binary(32) NOT NULL,
        browser_hash binary(32) NOT NULL,
        nonce varchar(128) NOT NULL,
        code_verifier varchar(128) NOT NULL,
        created_at datetime2(3) NOT NULL CONSTRAINT df_oauth_login_requests_created_at DEFAULT SYSUTCDATETIME(),
        expires_at datetime2(3) NOT NULL,
        CONSTRAINT pk_oauth_login_requests PRIMARY KEY (state_hash),
        CONSTRAINT ck_oauth_login_requests_expiry CHECK (expires_at > created_at)
    );

    CREATE INDEX ix_oauth_login_requests_expiry ON dbo.oauth_login_requests (expires_at);

    INSERT INTO dbo.schema_migrations (version) VALUES ('001_player_accounts');

    COMMIT TRANSACTION;
    PRINT '001_player_accounts applied.';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
