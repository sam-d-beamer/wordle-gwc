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

    IF NOT EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '007_hole_times')
        THROW 50003, 'Run 007_hole_times before this migration.', 1;

    IF EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '008_ruleset_2')
    BEGIN
        COMMIT TRANSACTION;
        PRINT '008_ruleset_2 already applied.';
        RETURN;
    END;

    -- Ruleset 2: series of rounds, one hole a day, and every score component stored separately.
    -- Statements that use a column added in this script run through EXEC so the batch compiles first.

    -- word_source: 'daily' plays the day's NYT Wordle, 'random' a word picked by the server.
    -- Existing leagues keep random words; a player may only be in one 'daily' league (checked by the API).
    ALTER TABLE dbo.leagues ADD
        word_source varchar(8) NOT NULL CONSTRAINT df_leagues_word_source DEFAULT 'random',
        holiday_calendar varchar(16) NOT NULL CONSTRAINT df_leagues_holiday_calendar DEFAULT 'AU-NSW';
    ALTER TABLE dbo.leagues DROP CONSTRAINT df_leagues_ruleset_version;
    ALTER TABLE dbo.leagues ADD CONSTRAINT df_leagues_ruleset_version DEFAULT 2 FOR ruleset_version;
    UPDATE dbo.leagues SET ruleset_version = 2;
    EXEC (N'ALTER TABLE dbo.leagues ADD CONSTRAINT ck_leagues_word_source CHECK (word_source IN (''daily'', ''random''));');

    -- Existing leagues restart. Their Ruleset 1 holes stay as history: they have no round, so nothing counts them.
    -- An open one is closed as it stands.
    UPDATE g SET status = 'dnf', points = 3, completed_at = SYSUTCDATETIME()
    FROM dbo.games AS g
    JOIN dbo.league_hole_entries AS e ON e.game_id = g.id
    JOIN dbo.league_holes AS h ON h.id = e.hole_id
    WHERE h.status = 'open' AND g.status = 'in_progress';
    UPDATE dbo.league_holes
    SET status = 'closed', closed_at = SYSUTCDATETIME(), outcome_kind = 'PENDING', outcome_source = 'rule'
    WHERE status = 'open';

    CREATE TABLE dbo.league_series (
        id uniqueidentifier NOT NULL CONSTRAINT df_league_series_id DEFAULT NEWID(),
        league_id uniqueidentifier NOT NULL,
        series_number smallint NOT NULL,
        -- The first day a hole can be played, in the league's timezone.
        starts_on date NOT NULL,
        started_at datetime2(3) NOT NULL CONSTRAINT df_league_series_started_at DEFAULT SYSUTCDATETIME(),
        completed_at datetime2(3) NULL,
        winner_player_id uniqueidentifier NULL,
        win_reason varchar(16) NULL,
        CONSTRAINT pk_league_series PRIMARY KEY (id),
        CONSTRAINT uq_league_series_number UNIQUE (league_id, series_number),
        CONSTRAINT fk_league_series_league FOREIGN KEY (league_id) REFERENCES dbo.leagues (id) ON DELETE CASCADE,
        CONSTRAINT fk_league_series_winner FOREIGN KEY (winner_player_id) REFERENCES dbo.players (id),
        CONSTRAINT ck_league_series_reason CHECK (win_reason IN ('rounds', 'hole_in_one', 'tiebreak')),
        CONSTRAINT ck_league_series_completed CHECK (
            (completed_at IS NULL AND winner_player_id IS NULL AND win_reason IS NULL)
            OR (completed_at IS NOT NULL AND winner_player_id IS NOT NULL AND win_reason IS NOT NULL)
        )
    );

    CREATE UNIQUE INDEX ux_league_series_one_active ON dbo.league_series (league_id) WHERE completed_at IS NULL;

    CREATE TABLE dbo.league_rounds (
        id uniqueidentifier NOT NULL CONSTRAINT df_league_rounds_id DEFAULT NEWID(),
        series_id uniqueidentifier NOT NULL,
        round_number smallint NOT NULL,
        -- What the next hole plays for. Both start afresh with each round.
        skins_value smallint NOT NULL CONSTRAINT df_league_rounds_skins DEFAULT -2,
        mfc_carry smallint NOT NULL CONSTRAINT df_league_rounds_mfc DEFAULT 0,
        -- Set once a potential series winner fails to win a closing hole, so the round's last hole must be won.
        must_win_last bit NOT NULL CONSTRAINT df_league_rounds_must_win DEFAULT 0,
        completed_at datetime2(3) NULL,
        winner_player_id uniqueidentifier NULL,
        CONSTRAINT pk_league_rounds PRIMARY KEY (id),
        CONSTRAINT uq_league_rounds_number UNIQUE (series_id, round_number),
        CONSTRAINT fk_league_rounds_series FOREIGN KEY (series_id) REFERENCES dbo.league_series (id) ON DELETE CASCADE,
        CONSTRAINT fk_league_rounds_winner FOREIGN KEY (winner_player_id) REFERENCES dbo.players (id),
        CONSTRAINT ck_league_rounds_values CHECK (skins_value <= -2 AND mfc_carry <= 0)
    );

    CREATE UNIQUE INDEX ux_league_rounds_one_active ON dbo.league_rounds (series_id) WHERE completed_at IS NULL;

    -- Players who shared a hole in one and are now playing tiebreaker holes for the series.
    CREATE TABLE dbo.league_tiebreakers (
        round_id uniqueidentifier NOT NULL,
        player_id uniqueidentifier NOT NULL,
        CONSTRAINT pk_league_tiebreakers PRIMARY KEY (round_id, player_id),
        CONSTRAINT fk_league_tiebreakers_round FOREIGN KEY (round_id) REFERENCES dbo.league_rounds (id) ON DELETE CASCADE,
        CONSTRAINT fk_league_tiebreakers_player FOREIGN KEY (player_id) REFERENCES dbo.players (id)
    );

    -- common_word now holds the required start word for both hole 1 (picked) and hole 2 (the last solution).
    ALTER TABLE dbo.league_holes DROP CONSTRAINT uq_league_holes_number;
    ALTER TABLE dbo.league_holes ADD
        round_id uniqueidentifier NULL,
        kind varchar(8) NOT NULL CONSTRAINT df_league_holes_kind DEFAULT 'normal',
        skins_value smallint NULL,
        -- What following clues earns on this hole; 0 when there is no bonus.
        mfc_value smallint NULL;

    EXEC (N'
        ALTER TABLE dbo.league_holes ADD
            CONSTRAINT fk_league_holes_round FOREIGN KEY (round_id) REFERENCES dbo.league_rounds (id),
            CONSTRAINT ck_league_holes_kind CHECK (kind IN (''normal'', ''tiebreak''));
        CREATE UNIQUE INDEX ux_league_holes_round_number
            ON dbo.league_holes (round_id, hole_number) WHERE round_id IS NOT NULL;
        -- Each day is one hole.
        CREATE UNIQUE INDEX ux_league_holes_one_a_day
            ON dbo.league_holes (league_id, play_date) WHERE round_id IS NOT NULL;
    ');

    -- Each part of a score is stored on its own when the hole closes. A tiebreaker hole scores nothing.
    ALTER TABLE dbo.league_hole_entries ADD
        wrong_start bit NOT NULL CONSTRAINT df_league_hole_entries_wrong_start DEFAULT 0,
        clues_followed bit NULL,
        golf_points smallint NULL,
        skins_points smallint NULL,
        speedle_points smallint NULL,
        mfc_points smallint NULL,
        hail_mary tinyint NULL;

    EXEC (N'
        ALTER TABLE dbo.league_hole_entries ADD CONSTRAINT ck_league_hole_entries_points CHECK (
            (golf_points IS NULL AND skins_points IS NULL AND speedle_points IS NULL AND mfc_points IS NULL)
            OR (golf_points BETWEEN -3 AND 3 AND skins_points <= 0 AND speedle_points IN (0, -1) AND mfc_points <= 0
                AND golf_points IS NOT NULL AND skins_points IS NOT NULL
                AND speedle_points IS NOT NULL AND mfc_points IS NOT NULL)
        );
    ');

    INSERT INTO dbo.schema_migrations (version) VALUES ('008_ruleset_2');

    COMMIT TRANSACTION;
    PRINT '008_ruleset_2 applied.';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
