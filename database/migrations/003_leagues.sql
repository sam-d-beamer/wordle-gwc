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
        THROW 50003, 'Run 001_player_accounts before this migration.', 1;

    IF EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '003_leagues')
    BEGIN
        COMMIT TRANSACTION;
        PRINT '003_leagues already applied.';
        RETURN;
    END;

    -- A league is a group of players who compete under one ruleset version.
    -- The timezone decides each hole's authoritative date; it is a per-league setting
    -- because the league has not yet confirmed one (see the ruleset decision register).
    CREATE TABLE dbo.leagues (
        id uniqueidentifier NOT NULL CONSTRAINT df_leagues_id DEFAULT NEWID(),
        name nvarchar(60) NOT NULL,
        join_code char(8) COLLATE Latin1_General_100_BIN2 NOT NULL,
        timezone varchar(64) NOT NULL CONSTRAINT df_leagues_timezone DEFAULT 'Australia/Sydney',
        ruleset_version smallint NOT NULL CONSTRAINT df_leagues_ruleset_version DEFAULT 1,
        created_by uniqueidentifier NOT NULL,
        created_at datetime2(3) NOT NULL CONSTRAINT df_leagues_created_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT pk_leagues PRIMARY KEY (id),
        CONSTRAINT uq_leagues_join_code UNIQUE (join_code),
        CONSTRAINT fk_leagues_created_by FOREIGN KEY (created_by) REFERENCES dbo.players (id),
        CONSTRAINT ck_leagues_name CHECK (LEN(TRIM(name)) > 0),
        CONSTRAINT ck_leagues_join_code CHECK (join_code NOT LIKE '%[^A-Z2-9]%')
    );

    CREATE INDEX ix_leagues_created_by ON dbo.leagues (created_by);

    -- joined_at (then player_id) gives a stable member order for rotating phase selectors.
    CREATE TABLE dbo.league_members (
        league_id uniqueidentifier NOT NULL,
        player_id uniqueidentifier NOT NULL,
        role varchar(16) NOT NULL CONSTRAINT df_league_members_role DEFAULT 'member',
        joined_at datetime2(3) NOT NULL CONSTRAINT df_league_members_joined_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT pk_league_members PRIMARY KEY (league_id, player_id),
        CONSTRAINT fk_league_members_league FOREIGN KEY (league_id) REFERENCES dbo.leagues (id) ON DELETE CASCADE,
        CONSTRAINT fk_league_members_player FOREIGN KEY (player_id) REFERENCES dbo.players (id),
        CONSTRAINT ck_league_members_role CHECK (role IN ('owner', 'member'))
    );

    CREATE INDEX ix_league_members_player ON dbo.league_members (player_id, league_id);

    -- Exactly one owner per league.
    CREATE UNIQUE INDEX ux_league_members_one_owner ON dbo.league_members (league_id) WHERE role = 'owner';

    INSERT INTO dbo.schema_migrations (version) VALUES ('003_leagues');

    COMMIT TRANSACTION;
    PRINT '003_leagues applied.';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
