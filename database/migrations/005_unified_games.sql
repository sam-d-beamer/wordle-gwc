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

    IF OBJECT_ID(N'dbo.league_hole_entries', N'U') IS NULL
        THROW 50003, 'Run 004_league_holes before this migration.', 1;

    IF EXISTS (SELECT 1 FROM dbo.schema_migrations WHERE version = '005_unified_games')
    BEGIN
        COMMIT TRANSACTION;
        PRINT '005_unified_games already applied.';
        RETURN;
    END;

    -- Every saved game (signed-in Practice, Solo and League) lives in dbo.games, and every guess in
    -- dbo.game_guesses. League tables keep only league data and point at the player's game.
    -- Statements that use a column added in this script run through EXEC so the batch compiles first.

    ALTER TABLE dbo.games ADD
        mode varchar(8) NOT NULL CONSTRAINT df_games_mode DEFAULT 'solo',
        -- Practice is played in the browser; this id lets a retried save be recognised.
        client_ref uniqueidentifier NULL;

    ALTER TABLE dbo.games DROP CONSTRAINT ck_games_status;
    ALTER TABLE dbo.games DROP CONSTRAINT ck_games_completion;
    DROP INDEX ux_games_one_in_progress_per_player ON dbo.games;

    EXEC (N'
        ALTER TABLE dbo.games ADD
            CONSTRAINT ck_games_mode CHECK (mode IN (''practice'', ''solo'', ''league'')),
            CONSTRAINT ck_games_status CHECK (status IN (''in_progress'', ''solved'', ''unsolved'', ''dnf'')),
            CONSTRAINT ck_games_completion CHECK (
                (status = ''in_progress'' AND points IS NULL AND completed_at IS NULL)
                OR (status = ''solved'' AND attempts >= 1 AND points = attempts - 4 AND completed_at IS NOT NULL)
                OR (status = ''unsolved'' AND attempts = 6 AND points = 3 AND completed_at IS NOT NULL)
                -- Only a league hole closed by its owner can leave a game unfinished.
                OR (status = ''dnf'' AND mode = ''league'' AND attempts < 6 AND points = 3 AND completed_at IS NOT NULL)
            ),
            -- Practice games are saved once they finish, and only Practice games carry a client id.
            CONSTRAINT ck_games_practice CHECK (
                (mode = ''practice'' AND client_ref IS NOT NULL AND status <> ''in_progress'')
                OR (mode <> ''practice'' AND client_ref IS NULL)
            );

        -- A player has at most one unfinished Solo hole, so repeated or concurrent starts reuse it.
        CREATE UNIQUE INDEX ux_games_one_solo_in_progress
            ON dbo.games (player_id) WHERE status = ''in_progress'' AND mode = ''solo'';

        CREATE UNIQUE INDEX ux_games_practice_client_ref
            ON dbo.games (player_id, client_ref) WHERE client_ref IS NOT NULL;
    ');

    -- Move each league entry into a league game, keeping its result, timestamps and guesses.
    ALTER TABLE dbo.league_hole_entries ADD game_id uniqueidentifier NULL;

    EXEC (N'
        UPDATE dbo.league_hole_entries SET game_id = NEWID();

        INSERT INTO dbo.games (id, player_id, answer, mode, status, attempts, points, started_at, completed_at)
        SELECT e.game_id, e.player_id, h.answer, ''league'', e.status, e.attempts, e.points, e.started_at, e.completed_at
        FROM dbo.league_hole_entries AS e
        JOIN dbo.league_holes AS h ON h.id = e.hole_id;

        INSERT INTO dbo.game_guesses (game_id, guess_number, word, feedback, created_at)
        SELECT e.game_id, g.guess_number, g.word, g.feedback, g.created_at
        FROM dbo.league_hole_guesses AS g
        JOIN dbo.league_hole_entries AS e ON e.hole_id = g.hole_id AND e.player_id = g.player_id;
    ');

    DROP TABLE dbo.league_hole_guesses;

    ALTER TABLE dbo.league_hole_entries DROP CONSTRAINT ck_league_hole_entries_result;
    ALTER TABLE dbo.league_hole_entries DROP CONSTRAINT ck_league_hole_entries_status;
    ALTER TABLE dbo.league_hole_entries DROP CONSTRAINT ck_league_hole_entries_attempts;
    ALTER TABLE dbo.league_hole_entries DROP CONSTRAINT df_league_hole_entries_status;
    ALTER TABLE dbo.league_hole_entries DROP CONSTRAINT df_league_hole_entries_attempts;
    ALTER TABLE dbo.league_hole_entries DROP CONSTRAINT df_league_hole_entries_started_at;
    ALTER TABLE dbo.league_hole_entries DROP COLUMN status, attempts, points, started_at, completed_at;

    -- One game per player per hole, and each league game belongs to exactly one hole entry.
    -- The game copies the hole's answer when it is created.
    EXEC (N'
        ALTER TABLE dbo.league_hole_entries ALTER COLUMN game_id uniqueidentifier NOT NULL;
        ALTER TABLE dbo.league_hole_entries ADD
            CONSTRAINT uq_league_hole_entries_game UNIQUE (game_id),
            CONSTRAINT fk_league_hole_entries_game FOREIGN KEY (game_id) REFERENCES dbo.games (id);
    ');

    INSERT INTO dbo.schema_migrations (version) VALUES ('005_unified_games');

    COMMIT TRANSACTION;
    PRINT '005_unified_games applied.';
END TRY
BEGIN CATCH
    IF XACT_STATE() <> 0
        ROLLBACK TRANSACTION;
    THROW;
END CATCH;
