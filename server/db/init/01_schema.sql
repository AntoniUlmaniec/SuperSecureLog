-- SuperSecureLog – schemat bazy (PostgreSQL 16 + TimescaleDB)
-- Zgodny z docs/data_format.md, wersja formatu 1.
-- Wykonuje się automatycznie przy pierwszym starcie kontenera.
-- Ręcznie: psql -h localhost -U ssl -d ssl -f db/init/01_schema.sql

CREATE EXTENSION IF NOT EXISTS timescaledb;

-- ---------------------------------------------------------------- czujniki (mapa)
-- Ramki nie niosą GPS – położenie stosu trzymamy tutaj (docs/data_format.md, "Location").
CREATE TABLE IF NOT EXISTS wezly (
    wezel        SMALLINT PRIMARY KEY CHECK (wezel BETWEEN 1 AND 254),
    nazwa_stosu  TEXT NOT NULL,
    lat          DOUBLE PRECISION,
    lon          DOUBLE PRECISION,
    uwagi        TEXT,
    dodano       TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- przykładowy wpis – popraw nazwę i współrzędne na prawdziwe
INSERT INTO wezly (wezel, nazwa_stosu, lat, lon, uwagi)
VALUES (1, 'Stos testowy 1', 50.0647, 19.9450, 'przyklad - zmien na prawdziwe polozenie')
ON CONFLICT (wezel) DO NOTHING;

-- ---------------------------------------------------------------- zdarzenia czujników
-- ev: alarm | podejrzane | info | zyje | test
CREATE TABLE IF NOT EXISTS zdarzenia (
    czas         TIMESTAMPTZ NOT NULL,          -- zegar serwera w chwili odczytu linii
    ev           TEXT        NOT NULL,
    wezel        SMALLINT    NOT NULL,
    boot         INTEGER     NOT NULL,
    seq          INTEGER     NOT NULL,
    regula       SMALLINT    NOT NULL DEFAULT 0,
    opis         TEXT,
    bat_mv       INTEGER,                       -- 0 = brak pomiaru
    kat          REAL,
    drgania_ms   INTEGER,
    silnik_pct   SMALLINT,
    pik_hz       INTEGER,
    pobudka      TEXT,
    pobudki      INTEGER,
    flagi        TEXT[]      NOT NULL DEFAULT '{}',
    utracone     INTEGER     NOT NULL DEFAULT 0,
    restart      BOOLEAN     NOT NULL DEFAULT false,
    t_ms         BIGINT,                        -- uptime odbiornika, nie zegar
    raw          TEXT,
    testowe      BOOLEAN     NOT NULL DEFAULT false   -- ev='test' albo flaga 'test'
);
SELECT create_hypertable('zdarzenia', by_range('czas', INTERVAL '7 days'), if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS zdarzenia_wezel_czas ON zdarzenia (wezel, czas DESC);
CREATE INDEX IF NOT EXISTS zdarzenia_ev_czas    ON zdarzenia (ev, czas DESC);

-- Unikalność (wezel, boot, seq). W hypertabeli indeks unikalny musiałby zawierać "czas",
-- więc klucz trzymamy w zwykłej tabeli; serwer wstawia tu najpierw (ON CONFLICT DO NOTHING).
CREATE TABLE IF NOT EXISTS ramki_odebrane (
    wezel  SMALLINT    NOT NULL,
    boot   INTEGER     NOT NULL,
    seq    INTEGER     NOT NULL,
    czas   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (wezel, boot, seq)
);

-- ---------------------------------------------------------------- zdarzenia odbiornika
-- ev: start | blad | odrzucona | powtorka_odrzucona | reset_licznikow (+ nieznane)
CREATE TABLE IF NOT EXISTS zdarzenia_odbiornika (
    czas          TIMESTAMPTZ NOT NULL,
    ev            TEXT        NOT NULL,
    opis          TEXT,
    powod         TEXT,                         -- odrzucona: mac | wersja
    wezel         SMALLINT,
    boot          INTEGER,
    seq           INTEGER,
    ostatni_boot  INTEGER,
    ostatni_seq   INTEGER,
    raw           TEXT,
    dane          JSONB       NOT NULL           -- cała linia, na wypadek nowych pól
);
SELECT create_hypertable('zdarzenia_odbiornika', by_range('czas', INTERVAL '30 days'), if_not_exists => TRUE);

-- ---------------------------------------------------------------- widoki
-- Ostatni kontakt z każdym czujnikiem (do wykrywania "martwego" czujnika: brak zyje > 6 h).
CREATE OR REPLACE VIEW ostatni_kontakt AS
SELECT w.wezel, w.nazwa_stosu, w.lat, w.lon,
       z.ostatnio, z.ostatni_bat_mv,
       now() - z.ostatnio AS od_ostatniego,
       (z.ostatnio IS NULL OR now() - z.ostatnio > INTERVAL '6 hours 30 minutes') AS brak_kontaktu
FROM wezly w
LEFT JOIN LATERAL (
    SELECT czas AS ostatnio, bat_mv AS ostatni_bat_mv
    FROM zdarzenia
    WHERE wezel = w.wezel AND NOT testowe
    ORDER BY czas DESC LIMIT 1
) z ON true;

-- Ostatnie alarmy i podejrzane zdarzenia z nazwą stosu
CREATE OR REPLACE VIEW alarmy AS
SELECT z.czas, z.ev, z.wezel, w.nazwa_stosu, z.regula, z.opis, z.kat, z.drgania_ms,
       z.silnik_pct, z.pik_hz, z.flagi, z.boot, z.seq
FROM zdarzenia z
LEFT JOIN wezly w USING (wezel)
WHERE z.ev IN ('alarm', 'podejrzane') AND NOT z.testowe
ORDER BY z.czas DESC;

-- ---------------------------------------------------------------- agregat godzinowy (wykresy)
CREATE MATERIALIZED VIEW IF NOT EXISTS zdarzenia_godzinowo
WITH (timescaledb.continuous) AS
SELECT time_bucket(INTERVAL '1 hour', czas) AS godzina,
       wezel,
       count(*) FILTER (WHERE ev = 'alarm')      AS alarmy,
       count(*) FILTER (WHERE ev = 'podejrzane') AS podejrzane,
       count(*) FILTER (WHERE ev = 'info')       AS info,
       count(*) FILTER (WHERE ev = 'zyje')       AS zyje,
       max(kat)          AS max_kat,
       max(drgania_ms)   AS max_drgania_ms,
       max(silnik_pct)   AS max_silnik_pct,
       min(NULLIF(bat_mv, 0)) AS min_bat_mv,
       sum(utracone)     AS utracone
FROM zdarzenia
WHERE NOT testowe
GROUP BY godzina, wezel
WITH NO DATA;

SELECT add_continuous_aggregate_policy('zdarzenia_godzinowo',
    start_offset => INTERVAL '3 days', end_offset => INTERVAL '1 hour',
    schedule_interval => INTERVAL '30 minutes', if_not_exists => TRUE);

-- ---------------------------------------------------------------- kompresja starych danych
ALTER TABLE zdarzenia SET (timescaledb.compress, timescaledb.compress_segmentby = 'wezel',
                           timescaledb.compress_orderby = 'czas DESC');
SELECT add_compression_policy('zdarzenia', INTERVAL '30 days', if_not_exists => TRUE);
