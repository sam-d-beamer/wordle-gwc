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

    IF NOT EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '005_unified_games')
        THROW 50003, 'Run 005_unified_games before this migration.', 1;

    IF EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '006_daily_puzzles')
    BEGIN
        COMMIT TRANSACTION;
        PRINT '006_daily_puzzles already applied.';
        RETURN;
    END;

    -- One puzzle per date, fetched from the NYT on first use and never changed afterwards.
    CREATE TABLE dbo.daily_puzzles (
        puzzle_date date NOT NULL,
        answer char(5) COLLATE Latin1_General_100_BIN2 NOT NULL,
        source varchar(16) NOT NULL,
        source_id int NULL,
        fetched_at datetime2(3) NOT NULL CONSTRAINT df_daily_puzzles_fetched_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT pk_daily_puzzles PRIMARY KEY (puzzle_date),
        CONSTRAINT ck_daily_puzzles_answer CHECK (answer NOT LIKE '%[^a-z]%'),
        CONSTRAINT ck_daily_puzzles_source CHECK (source IN ('nyt'))
    );

    -- Daily games are ordinary games (mode 'daily'); this links each one to its date. One per player per day.
    CREATE TABLE dbo.daily_games (
        puzzle_date date NOT NULL,
        player_id uniqueidentifier NOT NULL,
        game_id uniqueidentifier NOT NULL,
        CONSTRAINT pk_daily_games PRIMARY KEY (puzzle_date, player_id),
        CONSTRAINT uq_daily_games_game UNIQUE (game_id),
        CONSTRAINT fk_daily_games_puzzle FOREIGN KEY (puzzle_date) REFERENCES dbo.daily_puzzles (puzzle_date),
        CONSTRAINT fk_daily_games_player FOREIGN KEY (player_id) REFERENCES dbo.players (id),
        CONSTRAINT fk_daily_games_game FOREIGN KEY (game_id) REFERENCES dbo.games (id)
    );

    CREATE INDEX ix_daily_games_player ON dbo.daily_games (player_id, puzzle_date DESC);

    ALTER TABLE dbo.games DROP CONSTRAINT ck_games_mode;
    ALTER TABLE dbo.games ADD CONSTRAINT ck_games_mode CHECK (mode IN ('practice', 'solo', 'league', 'daily'));

    INSERT INTO dbo.schema_migrations (version) VALUES ('006_daily_puzzles');

    COMMIT TRANSACTION;
    PRINT '006_daily_puzzles applied.';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
