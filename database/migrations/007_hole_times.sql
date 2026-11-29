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

    IF NOT EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '006_daily_puzzles')
        THROW 50003, 'Run 006_daily_puzzles before this migration.', 1;

    IF EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '007_hole_times')
    BEGIN
        COMMIT TRANSACTION;
        PRINT '007_hole_times already applied.';
        RETURN;
    END;

    -- How long a finished hole took, in milliseconds, for speed accolades.
    -- Server-scored holes are timed by the server from the start of the hole to the last guess
    -- (a league game starts at its first guess). Practice is timed by the browser that played it.
    -- A hole a league owner closed early (dnf) has no time.
    ALTER TABLE dbo.games ADD duration_ms int NULL;

    EXEC (N'
        ALTER TABLE dbo.games ADD CONSTRAINT ck_games_duration CHECK (
            duration_ms IS NULL OR (duration_ms >= 0 AND status IN (''solved'', ''unsolved''))
        );

        UPDATE dbo.games
        SET duration_ms = DATEDIFF_BIG(millisecond, started_at, completed_at)
        WHERE status IN (''solved'', ''unsolved'') AND mode <> ''practice''
          AND DATEDIFF_BIG(millisecond, started_at, completed_at) BETWEEN 0 AND 2147483647;

        CREATE INDEX ix_games_fastest ON dbo.games (mode, status, attempts, duration_ms)
            INCLUDE (player_id) WHERE duration_ms IS NOT NULL;
    ');

    INSERT INTO dbo.schema_migrations (version) VALUES ('007_hole_times');

    COMMIT TRANSACTION;
    PRINT '007_hole_times applied.';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
