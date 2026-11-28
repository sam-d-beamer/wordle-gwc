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

    IF OBJECT_ID(N'dbo.leagues', N'U') IS NULL
        THROW 50003, 'Run 003_leagues before this migration.', 1;

    IF EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '004_league_holes')
    BEGIN
        COMMIT TRANSACTION;
        PRINT '004_league_holes already applied.';
        RETURN;
    END;

    -- One shared puzzle played by every league member. The answer stays server-side until the hole closes.
    -- outcome_* records who won the Skins; PENDING means the rules cannot decide it without the league.
    CREATE TABLE dbo.league_holes (
        id uniqueidentifier NOT NULL CONSTRAINT df_league_holes_id DEFAULT NEWID(),
        league_id uniqueidentifier NOT NULL,
        hole_number smallint NOT NULL,
        answer char(5) COLLATE Latin1_General_100_BIN2 NOT NULL,
        status varchar(8) NOT NULL CONSTRAINT df_league_holes_status DEFAULT 'open',
        selector_player_id uniqueidentifier NOT NULL,
        common_word char(5) COLLATE Latin1_General_100_BIN2 NULL,
        play_date date NOT NULL,
        ruleset_version smallint NOT NULL,
        opened_by uniqueidentifier NOT NULL,
        opened_at datetime2(3) NOT NULL CONSTRAINT df_league_holes_opened_at DEFAULT SYSUTCDATETIME(),
        closed_at datetime2(3) NULL,
        outcome_kind varchar(8) NULL,
        outcome_player_id uniqueidentifier NULL,
        outcome_source varchar(16) NULL,
        CONSTRAINT pk_league_holes PRIMARY KEY (id),
        CONSTRAINT uq_league_holes_number UNIQUE (league_id, hole_number),
        CONSTRAINT fk_league_holes_league FOREIGN KEY (league_id) REFERENCES dbo.leagues (id) ON DELETE CASCADE,
        CONSTRAINT fk_league_holes_selector FOREIGN KEY (selector_player_id) REFERENCES dbo.players (id),
        CONSTRAINT fk_league_holes_opened_by FOREIGN KEY (opened_by) REFERENCES dbo.players (id),
        CONSTRAINT fk_league_holes_outcome_player FOREIGN KEY (outcome_player_id) REFERENCES dbo.players (id),
        CONSTRAINT ck_league_holes_number CHECK (hole_number >= 1),
        CONSTRAINT ck_league_holes_status CHECK (status IN ('open', 'closed')),
        CONSTRAINT ck_league_holes_answer CHECK (answer NOT LIKE '%[^a-z]%'),
        CONSTRAINT ck_league_holes_common_word CHECK (common_word IS NULL OR common_word NOT LIKE '%[^a-z]%'),
        CONSTRAINT ck_league_holes_outcome_kind CHECK (outcome_kind IS NULL OR outcome_kind IN ('WINNER', 'TIE', 'PENDING')),
        CONSTRAINT ck_league_holes_outcome_source CHECK (outcome_source IS NULL OR outcome_source IN ('rule', 'adjudication')),
        CONSTRAINT ck_league_holes_outcome_winner CHECK (
            (outcome_kind = 'WINNER' AND outcome_player_id IS NOT NULL)
            OR (ISNULL(outcome_kind, '') <> 'WINNER' AND outcome_player_id IS NULL)
        ),
        CONSTRAINT ck_league_holes_closed CHECK (
            (status = 'open' AND closed_at IS NULL AND outcome_kind IS NULL)
            OR (status = 'closed' AND closed_at IS NOT NULL AND outcome_kind IS NOT NULL)
        )
    );

    -- A league has at most one unfinished hole.
    CREATE UNIQUE INDEX ux_league_holes_one_open ON dbo.league_holes (league_id) WHERE status = 'open';

    CREATE TABLE dbo.league_hole_entries (
        hole_id uniqueidentifier NOT NULL,
        player_id uniqueidentifier NOT NULL,
        status varchar(12) NOT NULL CONSTRAINT df_league_hole_entries_status DEFAULT 'in_progress',
        attempts tinyint NOT NULL CONSTRAINT df_league_hole_entries_attempts DEFAULT 0,
        points smallint NULL,
        started_at datetime2(3) NOT NULL CONSTRAINT df_league_hole_entries_started_at DEFAULT SYSUTCDATETIME(),
        completed_at datetime2(3) NULL,
        CONSTRAINT pk_league_hole_entries PRIMARY KEY (hole_id, player_id),
        CONSTRAINT fk_league_hole_entries_hole FOREIGN KEY (hole_id) REFERENCES dbo.league_holes (id) ON DELETE CASCADE,
        CONSTRAINT fk_league_hole_entries_player FOREIGN KEY (player_id) REFERENCES dbo.players (id),
        CONSTRAINT ck_league_hole_entries_status CHECK (status IN ('in_progress', 'solved', 'unsolved', 'dnf')),
        CONSTRAINT ck_league_hole_entries_attempts CHECK (attempts BETWEEN 0 AND 6),
        CONSTRAINT ck_league_hole_entries_result CHECK (
            (status = 'in_progress' AND points IS NULL AND completed_at IS NULL)
            OR (status = 'solved' AND attempts >= 1 AND points = attempts - 4 AND completed_at IS NOT NULL)
            OR (status = 'unsolved' AND attempts = 6 AND points = 3 AND completed_at IS NOT NULL)
            OR (status = 'dnf' AND attempts < 6 AND points = 3 AND completed_at IS NOT NULL)
        )
    );

    CREATE INDEX ix_league_hole_entries_player ON dbo.league_hole_entries (player_id, hole_id);

    CREATE TABLE dbo.league_hole_guesses (
        hole_id uniqueidentifier NOT NULL,
        player_id uniqueidentifier NOT NULL,
        guess_number tinyint NOT NULL,
        word char(5) COLLATE Latin1_General_100_BIN2 NOT NULL,
        feedback char(5) COLLATE Latin1_General_100_BIN2 NOT NULL,
        created_at datetime2(3) NOT NULL CONSTRAINT df_league_hole_guesses_created_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT pk_league_hole_guesses PRIMARY KEY (hole_id, player_id, guess_number),
        CONSTRAINT fk_league_hole_guesses_entry FOREIGN KEY (hole_id, player_id)
            REFERENCES dbo.league_hole_entries (hole_id, player_id) ON DELETE CASCADE,
        CONSTRAINT ck_league_hole_guesses_number CHECK (guess_number BETWEEN 1 AND 6),
        CONSTRAINT ck_league_hole_guesses_word CHECK (word NOT LIKE '%[^a-z]%'),
        CONSTRAINT ck_league_hole_guesses_feedback CHECK (feedback NOT LIKE '%[^cpa]%')
    );

    -- Every decision the league makes by hand is kept, so standings can be reproduced and audited.
    CREATE TABLE dbo.league_hole_adjudications (
        id uniqueidentifier NOT NULL CONSTRAINT df_league_hole_adjudications_id DEFAULT NEWID(),
        hole_id uniqueidentifier NOT NULL,
        actor_id uniqueidentifier NOT NULL,
        outcome_kind varchar(8) NOT NULL,
        outcome_player_id uniqueidentifier NULL,
        note nvarchar(200) NULL,
        created_at datetime2(3) NOT NULL CONSTRAINT df_league_hole_adjudications_created_at DEFAULT SYSUTCDATETIME(),
        CONSTRAINT pk_league_hole_adjudications PRIMARY KEY (id),
        CONSTRAINT fk_league_hole_adjudications_hole FOREIGN KEY (hole_id) REFERENCES dbo.league_holes (id) ON DELETE CASCADE,
        CONSTRAINT fk_league_hole_adjudications_actor FOREIGN KEY (actor_id) REFERENCES dbo.players (id),
        CONSTRAINT fk_league_hole_adjudications_player FOREIGN KEY (outcome_player_id) REFERENCES dbo.players (id),
        CONSTRAINT ck_league_hole_adjudications_kind CHECK (outcome_kind IN ('WINNER', 'TIE')),
        CONSTRAINT ck_league_hole_adjudications_winner CHECK (
            (outcome_kind = 'WINNER' AND outcome_player_id IS NOT NULL)
            OR (outcome_kind = 'TIE' AND outcome_player_id IS NULL)
        )
    );

    CREATE INDEX ix_league_hole_adjudications_hole ON dbo.league_hole_adjudications (hole_id, created_at);

    INSERT INTO dbo.schema_migrations (version) VALUES ('004_league_holes');

    COMMIT TRANSACTION;
    PRINT '004_league_holes applied.';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
