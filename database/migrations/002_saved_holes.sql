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

    IF EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '002_saved_holes')
    BEGIN
        COMMIT TRANSACTION;
        PRINT '002_saved_holes already applied.';
        RETURN;
    END;

    -- One solo hole (a single Wordle-style puzzle) played by a signed-in player.
    -- The answer stays on the server until the hole is finished.
    CREATE TABLE dbo.games (
        id uniqueidentifier NOT NULL CONSTRAINT df_games_id DEFAULT NEWID(),
        player_id uniqueidentifier NOT NULL,
        answer char(5) COLLATE Latin1_General_100_BIN2 NOT NULL,
        status varchar(16) NOT NULL CONSTRAINT df_games_status DEFAULT 'in_progress',
        attempts tinyint NOT NULL CONSTRAINT df_games_attempts DEFAULT 0,
        points smallint NULL,
        started_at datetime2(3) NOT NULL CONSTRAINT df_games_started_at DEFAULT SYSUTCDATETIME(),
        completed_at datetime2(3) NULL,
        CONSTRAINT pk_games PRIMARY KEY (id),
        CONSTRAINT fk_games_player FOREIGN KEY (player_id) REFERENCES dbo.players (id) ON DELETE CASCADE,
        CONSTRAINT ck_games_status CHECK (status IN ('in_progress', 'solved', 'unsolved')),
        CONSTRAINT ck_games_attempts CHECK (attempts BETWEEN 0 AND 6),
        CONSTRAINT ck_games_answer CHECK (answer NOT LIKE '%[^a-z]%'),
        CONSTRAINT ck_games_completion CHECK (
            (status = 'in_progress' AND points IS NULL AND completed_at IS NULL)
            OR (status = 'solved' AND attempts >= 1 AND points = attempts - 4 AND completed_at IS NOT NULL)
            OR (status = 'unsolved' AND attempts = 6 AND points = 3 AND completed_at IS NOT NULL)
        )
    );

    -- A player has at most one unfinished hole, so repeated or concurrent starts reuse it.
    CREATE UNIQUE INDEX ux_games_one_in_progress_per_player
        ON dbo.games (player_id) WHERE status = 'in_progress';

    CREATE INDEX ix_games_player_history ON dbo.games (player_id, started_at DESC);

    CREATE TABLE dbo.game_guesses (
        game_id uniqueidentifier NOT NULL,
        guess_number tinyint NOT NULL,
        word char(5) COLLATE Latin1_General_100_BIN2 NOT NULL,
        feedback char(5) COLLATE Latin1_General_100_BIN2 NOT NULL,
        created_at datetime2(3) NOT NULL CONSTRAINT df_game_guesses_created_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT pk_game_guesses PRIMARY KEY (game_id, guess_number),
        CONSTRAINT fk_game_guesses_game FOREIGN KEY (game_id) REFERENCES dbo.games (id) ON DELETE CASCADE,
        CONSTRAINT ck_game_guesses_number CHECK (guess_number BETWEEN 1 AND 6),
        CONSTRAINT ck_game_guesses_word CHECK (word NOT LIKE '%[^a-z]%'),
        -- c = correct, p = present, a = absent
        CONSTRAINT ck_game_guesses_feedback CHECK (feedback NOT LIKE '%[^cpa]%')
    );

    INSERT INTO dbo.schema_migrations (version) VALUES ('002_saved_holes');

    COMMIT TRANSACTION;
    PRINT '002_saved_holes applied.';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
